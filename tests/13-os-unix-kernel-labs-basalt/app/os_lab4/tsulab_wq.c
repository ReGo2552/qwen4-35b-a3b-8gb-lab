#include <linux/module.h>
#include <linux/kernel.h>
#include <linux/init.h>
#include <linux/workqueue.h>
#include <linux/slab.h>
#include <linux/delay.h>
#include <linux/mutex.h>
#include <linux/list.h>
#include <linux/proc_fs.h>
#include <linux/seq_file.h>
#include <linux/random.h>

#define TSU_PROC_NAME "tsulab"

/* Собственный объект работы: work_struct плюс данные задания. */
struct lab_work {
	struct work_struct work;
	struct list_head list;
	unsigned int id;
	unsigned int stages;
	unsigned int completed;
	bool cancelled;
};

/* Параметры очереди и количество работ задаются программой
   (можно переопределить при загрузке: insmod tsulab_wq.ko ...) */
static unsigned int max_active = 2;
module_param(max_active, uint, 0644);
MODULE_PARM_DESC(max_active, "Число одновременно выполняемых работ");

static unsigned int num_works = 4;
module_param(num_works, uint, 0644);
MODULE_PARM_DESC(num_works, "Количество работ, ставимых в очередь при загрузке");

static struct workqueue_struct *tsu_queue;
static struct proc_dir_entry *tsu_proc;

static LIST_HEAD(work_list);
static DEFINE_MUTEX(work_mutex);
static unsigned int next_id;

static void lab_work_handler(struct work_struct *work)
{
	struct lab_work *item = container_of(work, struct lab_work, work);
	unsigned int stage;

	pr_info("tsulab: work %u started\n", item->id);

	for (stage = 0; stage < item->stages; ++stage) {
		mutex_lock(&work_mutex);
		bool cancel = item->cancelled;
		mutex_unlock(&work_mutex);

		if (cancel) {
			pr_info("tsulab: work %u cancelled at stage %u/%u\n",
				item->id, stage, item->stages);
			return;
		}

		pr_info("tsulab: work %u: stage %u/%u\n",
			item->id, stage + 1, item->stages);

		/* Засыпающее ожидание: этап не менее одной секунды */
		msleep(1000);

		mutex_lock(&work_mutex);
		item->completed = stage + 1;
		mutex_unlock(&work_mutex);
	}

	pr_info("tsulab: work %u finished\n", item->id);
}

static int tsu_proc_show(struct seq_file *m, void *v)
{
	struct lab_work *item;

	if (tsu_queue)
		seq_printf(m, "queue: tsulab_wq (max_active=%u)\n", max_active);

	mutex_lock(&work_mutex);
	list_for_each_entry(item, &work_list, list)
		seq_printf(m, "work %u: stage %u/%u %s\n",
			   item->id, item->completed, item->stages,
			   item->cancelled ? "(cancelling)" : "");
	mutex_unlock(&work_mutex);

	return 0;
}

static int tsu_proc_open(struct inode *inode, struct file *file)
{
	return single_open(file, tsu_proc_show, NULL);
}

static const struct proc_ops tsu_proc_ops = {
	.proc_open	= tsu_proc_open,
	.proc_read	= seq_read,
	.proc_lseek	= seq_lseek,
	.proc_release	= single_release,
};

static int __init tsu_init(void)
{
	unsigned int queued = 0, i;

	tsu_queue = alloc_workqueue("tsulab_wq", WQ_UNBOUND, max_active);
	if (!tsu_queue)
		return -ENOMEM;

	tsu_proc = proc_create(TSU_PROC_NAME, 0444, NULL, &tsu_proc_ops);
	if (!tsu_proc) {
		destroy_workqueue(tsu_queue);
		tsu_queue = NULL;
		return -ENOMEM;
	}

	mutex_lock(&work_mutex);
	for (i = 0; i < num_works; ++i) {
		struct lab_work *item;

		item = kmalloc(sizeof(*item), GFP_KERNEL);
		if (!item)
			break;

		item->id = next_id++;
		/* Случайные параметры работы: 2..5 этапов */
		item->stages = 2 + get_random_u32_below(4);
		item->completed = 0;
		item->cancelled = false;
		INIT_WORK(&item->work, lab_work_handler);
		list_add_tail(&item->list, &work_list);
		queue_work(tsu_queue, &item->work);
		queued++;
	}
	mutex_unlock(&work_mutex);

	pr_info("tsulab: module loaded, %u works queued\n", queued);
	/* Загрузка завершается немедленно, не дожидаясь работ */
	return 0;
}

static void __exit tsu_exit(void)
{
	struct lab_work *item, *tmp;

	/* 1. Прекращаем появление новых работ */
	proc_remove(tsu_proc);
	tsu_proc = NULL;

	/* 2. Просим выполняющиеся работы завершиться поскорее */
	mutex_lock(&work_mutex);
	list_for_each_entry(item, &work_list, list)
		item->cancelled = true;
	mutex_unlock(&work_mutex);

	/* 3. Ждём завершения/отмены каждой работы.
	      cancel_work_sync() нельзя вызывать под mutex: обработчик
	      берёт тот же mutex, возможен deadlock. */
	list_for_each_entry(item, &work_list, list)
		cancel_work_sync(&item->work);

	/* Информация о завершении или отмене всех работ */
	list_for_each_entry_safe(item, tmp, &work_list, list) {
		pr_info("tsulab: work %u %s (stage %u/%u)\n",
			item->id,
			item->cancelled ? "cancelled" : "completed",
			item->completed, item->stages);
		list_del(&item->list);
		kfree(item);
	}

	/* 4. Уничтожаем очередь — после ней модуль ничего не держит */
	destroy_workqueue(tsu_queue);
	tsu_queue = NULL;

	pr_info("tsulab: module unloaded, all works completed or cancelled\n");
}

module_init(tsu_init);
module_exit(tsu_exit);

MODULE_LICENSE("GPL");
MODULE_AUTHOR("Erik");
MODULE_DESCRIPTION("Long-running works in a Linux kernel workqueue");