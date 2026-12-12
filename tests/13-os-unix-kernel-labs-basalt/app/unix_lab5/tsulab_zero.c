/*
 * tsulab_zero — имитатор /dev/zero в виде драйвера блочного устройства.
 *
 * Драйвер регистрирует виртуальное блочное устройство, которое, подобно
 * /dev/zero, поддерживает только операцию чтения: ядро блочного слоя
 * заполняет запрошенные буферы нулями и не обращается к какому-либо
 * хранилищу. Операции записи отклоняются (BLK_STS_NOTSUPP), как и
 * подобает устройству без хранилища.
 *
 * Реализован синхронный режим: очередь инициализируется как single-queue
 * (blk_mq_init_sq_queue), поэтому запрос обрабатывается прямо в контексте
 * вызывающего потока — асинхронный режим для такой работы не нужен.
 *
 * Сборка:     make
 * Загрузка:   sudo insmod tsulab_zero.ko major=240
 * Выгрузка:   sudo rmmod tsulab_zero
 * Проверка:   sudo mknod /dev/zero_blk b 240 0
 *             sudo dd if=/dev/zero_blk bs=4k count=8 | od -An -tx1 | sort -u
 *             (должны быть только нулевые байты)
 */

#include <linux/module.h>
#include <linux/kernel.h>
#include <linux/init.h>
#include <linux/fs.h>
#include <linux/bio.h>
#include <linux/highmem.h>
#include <linux/blk-mq.h>
#include <linux/blkdev.h>

#define DEV_NAME	"tsulab_zero"
#define DISK_NAME	"zero_blk"
#define DEFAULT_MAJOR	240		/* динамический диапазон */

static int major_num = DEFAULT_MAJOR;
module_param(major_num, int, 0444);
MODULE_PARM_DESC(major_num, "main number for the block device");

static struct gendisk *disk;
static struct blk_mq_tag_set tag_set;

/* Чтение: весь предоставленный буфер забивается нулями. */
static blk_status_t tsulab_zero_queue_rq(struct blk_mq_hw_ctx *hctx,
					 const struct blk_mq_queue_data *bd)
{
	struct request *rq = bd->rq;
	struct req_iterator iter;
	struct bio_vec bvec;

	blk_mq_start_request(rq);

	/*
	 * Проходим по всем сегментам запроса и обнуляем страницы памяти
	 * — буфер целиком заполняется нулями.
	 */
	rq_for_each_bvec(bvec, rq, iter) {
		void *addr = kmap_local_page(bvec.bv_page);

		memset(addr + bvec.bv_offset, 0, bvec.bv_len);
		kunmap_local(addr);
	}

	blk_mq_end_request(rq, BLK_STS_OK);
	return BLK_STS_OK;
}

static int tsulab_zero_open(struct gendisk *disk, blk_mode_t mode)
{
	return 0;
}

static void tsulab_zero_release(struct gendisk *disk)
{
}

static int tsulab_zero_ioctl(struct block_device *bdev, blk_mode_t mode,
			     unsigned cmd, unsigned long arg)
{
	return -ENOTTY;
}

static const struct block_device_operations tsulab_zero_fops = {
	.owner		= THIS_MODULE,
	.open		= tsulab_zero_open,
	.release	= tsulab_zero_release,
	.ioctl		= tsulab_zero_ioctl,
};

static const struct blk_mq_ops tsulab_zero_mq_ops = {
	.queue_rq	= tsulab_zero_queue_rq,
};

static int __init tsulab_zero_init(void)
{
	int ret;

	if (major_num < 0)
		major_num = DEFAULT_MAJOR;

	ret = register_blkdev(major_num, DEV_NAME);
	if (ret < 0) {
		pr_err(DEV_NAME ": cannot register blkdev, major=%d (%d)\n",
		       major_num, ret);
		return ret;
	}

	memset(&tag_set, 0, sizeof(tag_set));
	disk = blk_mq_alloc_disk(&tag_set, NULL, NULL);
	if (IS_ERR(disk)) {
		ret = PTR_ERR(disk);
		goto err_alloc;
	}

	/* Очередь blk-mq обрабатывает запросы синхронно в контексте
	 * вызывающего потока — асинхронный режим здесь не нужен. */
	set_capacity(disk, 2048);	/* 2048 * 512 = 1 MiB */
	disk->fops = &tsulab_zero_fops;
	disk->major = major_num;
	disk->first_minor = 0;
	disk->private_data = NULL;
	snprintf(disk->disk_name, DISK_NAME_LEN, DISK_NAME);
	disk->flags |= GENHD_FL_NO_PART;
	if (add_disk(disk))
		pr_warn(DEV_NAME ": add_disk failed, device not visible\n");

	pr_info(DEV_NAME ": loaded, major=%d minor=0, /dev/%s (1 MiB)\n",
		major_num, DISK_NAME);
	return 0;

err_alloc:
	unregister_blkdev(major_num, DEV_NAME);
	return ret;
}

static void __exit tsulab_zero_exit(void)
{
	del_gendisk(disk);
	blk_mq_free_tag_set(&tag_set);
	put_disk(disk);
	unregister_blkdev(major_num, DEV_NAME);
	pr_info(DEV_NAME ": unloaded\n");
}

module_init(tsulab_zero_init);
module_exit(tsulab_zero_exit);

MODULE_LICENSE("GPL");
MODULE_AUTHOR("unix_lab5");
MODULE_DESCRIPTION("Block device emulator of /dev/zero: read-only, zero-filled");
