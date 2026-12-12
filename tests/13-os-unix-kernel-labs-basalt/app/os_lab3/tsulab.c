#include <linux/kernel.h>
#include <linux/module.h>
#include <linux/printk.h>
#include <linux/proc_fs.h>
#include <linux/version.h>
#include <linux/uaccess.h>
#include <linux/ktime.h>

static struct proc_dir_entry *proc_file;

static ssize_t procfile_read(struct file *file, char __user *buffer,
                             size_t buffer_length, loff_t *offset)
{
    char message[64];
    size_t length;

    if (*offset != 0)
        return 0;

    /* Вычисляемое значение: число секунд с момента загрузки системы */
    length = snprintf(message, sizeof(message),
                      "Seconds since boot: %lld\n",
                      ktime_get_seconds());

    length = min(length, buffer_length);
    if (copy_to_user(buffer, message, length))
        return -EFAULT;
    *offset += length;
    return length;
}

#if LINUX_VERSION_CODE >= KERNEL_VERSION(5, 6, 0)
static const struct proc_ops proc_file_ops = {
    .proc_read = procfile_read,
};
#else
static const struct file_operations proc_file_ops = {
    .read = procfile_read,
};
#endif

static int __init tsulab_init(void)
{
    pr_info("Welcome to the Tomsk State University\n");

    proc_file = proc_create("tsulab", 0644, NULL, &proc_file_ops);
    if (!proc_file) {
        pr_err("Failed to create /proc/tsulab\n");
        return -ENOMEM;
    }

    return 0;
}

static void __exit tsulab_exit(void)
{
    proc_remove(proc_file);
    pr_info("Tomsk State University forever!\n");
}

module_init(tsulab_init);
module_exit(tsulab_exit);

MODULE_LICENSE("GPL");
MODULE_AUTHOR("Erik");
MODULE_DESCRIPTION("TSU OS lab 3: kernel module with /proc file");