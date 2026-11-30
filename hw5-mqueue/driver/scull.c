/*
 * scull.c -- the bare scull char module
 *
 * Copyright (C) 2001 Alessandro Rubini and Jonathan Corbet
 * Copyright (C) 2001 O'Reilly & Associates
 *
 * The source code in this file can be freely used, adapted,
 * and redistributed in source or binary form, so long as an
 * acknowledgment appears in derived source files.  The citation
 * should list that the code comes from the book "Linux Device
 * Drivers" by Alessandro Rubini and Jonathan Corbet, published
 * by O'Reilly & Associates.   No warranty is attached;
 * we cannot take responsibility for errors or fitness for use.
 *
 */

#include <linux/module.h>
#include <linux/moduleparam.h>
#include <linux/init.h>

#include <linux/kernel.h>	/* printk() */
#include <linux/slab.h>		/* kmalloc() */
#include <linux/fs.h>		/* everything... */
#include <linux/errno.h>	/* error codes */
#include <linux/types.h>	/* size_t */
#include <linux/cdev.h>
#include <linux/mutex.h>	/* struct mutex */
#include <linux/semaphore.h>	/* struct semaphore */
#include <linux/string.h>	/* memcpy */
#include <linux/vmalloc.h>	/* vmalloc, vfree */

#include <linux/uaccess.h>	/* copy_*_user */

#include "scull.h"		/* local definitions */

/*
 * Our parameters which can be set at load time.
 */

static int scull_major =   SCULL_MAJOR;
static int scull_minor =   0;
static int scull_fifo_elemsz = SCULL_FIFO_ELEMSZ_DEFAULT; /* ELEMSZ */
static int scull_fifo_size   = SCULL_FIFO_SIZE_DEFAULT;   /* N      */

module_param(scull_major, int, S_IRUGO);
module_param(scull_minor, int, S_IRUGO);
module_param(scull_fifo_size, int, S_IRUGO);
module_param(scull_fifo_elemsz, int, S_IRUGO);

MODULE_AUTHOR("moksuz");
MODULE_LICENSE("Dual BSD/GPL");

static struct cdev scull_cdev;		/* Char device structure */

/*
 * The FIFO (message queue).
 * ONE flat char array of N slots. Each slot = [size_t len][ELEMSZ data bytes].
 * start = oldest full slot (next read), end = oldest empty slot (next write).
 * They are pointers into the array, NOT integer indices.
 */
static char *fifo;
static char *start;
static char *end;
static size_t slot_size;

/* Bounded-buffer synchronization */
static struct semaphore empty_slots;	/* counts free slots, starts at N */
static struct semaphore full_slots;	/* counts full slots, starts at 0 */
static struct mutex fifo_lock;		/* protects fifo, start, end */

/*
 * Open and close
 */

static int scull_open(struct inode *inode, struct file *filp)
{
	printk(KERN_INFO "scull open\n");
	return 0;          /* success */
}

static int scull_release(struct inode *inode, struct file *filp)
{
	printk(KERN_INFO "scull close\n");
	return 0;
}

/*
 * Read and Write
 */
static ssize_t scull_read(struct file *filp, char __user *buf, size_t count, loff_t *f_pos)
{
	size_t len;
	size_t n;

	if (!buf)
		return -EINVAL;

	/* wait for a full slot (interruptible sleep) */
	if (down_interruptible(&full_slots))
		return -ERESTARTSYS;
	/* lock the queue (interruptible sleep) */
	if (mutex_lock_interruptible(&fifo_lock)) {
		up(&full_slots);
		return -ERESTARTSYS;
	}

	/* the slot header holds the length that was written */
	memcpy(&len, start, sizeof(len));
	n = min(count, len);

	printk(KERN_INFO "scull read\n");
	if (copy_to_user(buf, start + sizeof(len), n)) {
		/* read failed: leave the entry in the queue */
		mutex_unlock(&fifo_lock);
		up(&full_slots);
		return -EFAULT;
	}

	/* consume the slot; wrap around at the end of the array */
	start += slot_size;
	if (start == fifo + (size_t)scull_fifo_size * slot_size)
		start = fifo;

	mutex_unlock(&fifo_lock);
	up(&empty_slots);
	return n;
}


static ssize_t scull_write(struct file *filp, const char __user *buf, size_t count, loff_t *f_pos)
{
	size_t len;

	if (!buf)
		return -EINVAL;

	/* wait for a free slot (interruptible sleep) */
	if (down_interruptible(&empty_slots))
		return -ERESTARTSYS;
	/* lock the queue (interruptible sleep) */
	if (mutex_lock_interruptible(&fifo_lock)) {
		up(&empty_slots);
		return -ERESTARTSYS;
	}

	len = min(count, (size_t)scull_fifo_elemsz);

	printk(KERN_INFO "scull write\n");
	if (copy_from_user(end + sizeof(len), buf, len)) {
		/* write failed: slot stays free */
		mutex_unlock(&fifo_lock);
		up(&empty_slots);
		return -EFAULT;
	}
	memcpy(end, &len, sizeof(len));

	/* fill the slot; wrap around at the end of the array */
	end += slot_size;
	if (end == fifo + (size_t)scull_fifo_size * slot_size)
		end = fifo;

	mutex_unlock(&fifo_lock);
	up(&full_slots);
	return len;
}

/*
 * The ioctl() implementation
 */
static long scull_ioctl(struct file *filp, unsigned int cmd, unsigned long arg)
{

	int err = 0;
	int retval = 0;
    
	/*
	 * extract the type and number bitfields, and don't decode
	 * wrong cmds: return ENOTTY (inappropriate ioctl) before access_ok()
	 */
	if (_IOC_TYPE(cmd) != SCULL_IOC_MAGIC) return -ENOTTY;
	if (_IOC_NR(cmd) > SCULL_IOC_MAXNR) return -ENOTTY;

	err = !access_ok((void __user *)arg, _IOC_SIZE(cmd));
	if (err) return -EFAULT;

	switch(cmd) {
	case SCULL_IOCGETELEMSZ:
		return scull_fifo_elemsz;

	default:  /* redundant, as cmd was checked against MAXNR */
		return -ENOTTY;
	}
	return retval;

}

struct file_operations scull_fops = {
	.owner 		= THIS_MODULE,
	.unlocked_ioctl = scull_ioctl,
	.open 		= scull_open,
	.release	= scull_release,
	.read 		= scull_read,
	.write 		= scull_write,
};

/*
 * Finally, the module stuff
 */

/*
 * The cleanup function is used to handle initialization failures as well.
 * Thefore, it must be careful to work correctly even if some of the items
 * have not been initialized
 */
void scull_cleanup_module(void)
{
	dev_t devno = MKDEV(scull_major, scull_minor);

	/* vfree(NULL) is a no-op, so this is safe when init failed early */
	vfree(fifo);
	fifo = NULL;

	/* Get rid of the char dev entry */
	cdev_del(&scull_cdev);

	/* cleanup_module is never called if registering failed */
	unregister_chrdev_region(devno, 1);
}

int scull_init_module(void)
{
	int result;
	dev_t dev = 0;

	/*
	 * Get a range of minor numbers to work with, asking for a dynamic
	 * major unless directed otherwise at load time.
	 */
	if (scull_major) {
		dev = MKDEV(scull_major, scull_minor);
		result = register_chrdev_region(dev, 1, "scull");
	} else {
		result = alloc_chrdev_region(&dev, scull_minor, 1, "scull");
		scull_major = MAJOR(dev);
	}
	if (result < 0) {
		printk(KERN_WARNING "scull: can't get major %d\n", scull_major);
		return result;
	}

	cdev_init(&scull_cdev, &scull_fops);
	scull_cdev.owner = THIS_MODULE;
	result = cdev_add (&scull_cdev, dev, 1);
	/* Fail gracefully if need be */
	if (result) {
		printk(KERN_NOTICE "Error %d adding scull character device\n", result);
		goto fail;
	}

	/* vmalloc: virtually contiguous memory, no small size cap (task says "limited only by kernel memory") */
	slot_size = sizeof(size_t) + scull_fifo_elemsz;
	fifo = vmalloc((size_t)scull_fifo_size * slot_size);
	if (!fifo) {
		result = -ENOMEM;
		goto fail;
	}
	start = end = fifo;	/* queue starts empty */

	sema_init(&empty_slots, scull_fifo_size);
	sema_init(&full_slots, 0);
	mutex_init(&fifo_lock);

	printk(KERN_INFO "scull: FIFO SIZE=%u, ELEMSZ=%u\n", scull_fifo_size, scull_fifo_elemsz);

	return 0; /* succeed */

  fail:
	scull_cleanup_module();
	return result;
}

module_init(scull_init_module);
module_exit(scull_cleanup_module);
