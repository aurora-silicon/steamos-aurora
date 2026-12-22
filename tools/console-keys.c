// SPDX-License-Identifier: MIT
// A console's keyboard tables in a file, for the real loadkeys and dumpkeys
// without a console (LD_PRELOAD): what the kernel keeps for its keyboard
// ioctls. CONSOLE names the file. An empty one is a console without any keys.
//
// The keys come first, then the combinations of the dead keys, then the
// strings: "cmp -n 134404" compares what a password is typed with.
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <linux/kd.h>
#include <linux/keyboard.h>
#include <stdarg.h>
#include <stddef.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <unistd.h>

struct console {
	unsigned char has[MAX_NR_KEYMAPS];
	unsigned short key[MAX_NR_KEYMAPS][NR_KEYS];
	struct kbdiacrsuc combinations;
	unsigned char string[MAX_NR_FUNC][512];
};
_Static_assert(offsetof(struct console, string) == 256 + 2 * 256 * 256 + 4 + 12 * 256, "cmp -n");

static struct console *console(void)
{
	static struct console *mapped;
	if (!mapped) {
		int file = open(getenv("CONSOLE"), O_RDWR | O_CREAT, 0600);
		if (file < 0 || ftruncate(file, sizeof *mapped))
			abort();
		mapped = mmap(NULL, sizeof *mapped, PROT_READ | PROT_WRITE, MAP_SHARED, file, 0);
		if (mapped == MAP_FAILED)
			abort();
		close(file);
	}
	return mapped;
}

static void set_combinations(const struct kbdiacruc *from, unsigned int count)
{
	struct kbdiacrsuc *to = &console()->combinations;
	memset(to, 0, sizeof *to);
	to->kb_cnt = count;
	memcpy(to->kbdiacruc, from, count * sizeof *from);
}

static int set_key(const struct kbentry *entry)
{
	struct console *c = console();
	unsigned short *table = c->key[entry->kb_table], value = entry->kb_value;
	if (!entry->kb_index && value == K_NOSUCHMAP) {
		c->has[entry->kb_table] = 0;
		memset(table, 0, sizeof c->key[0]);
		return 0;
	}
	if (!c->has[entry->kb_table]) {
		c->has[entry->kb_table] = 1;
		for (int i = 0; i < NR_KEYS; i++)
			table[i] = i ? K_HOLE : K_ALLOCATED;
	}
	if (entry->kb_index)
		table[entry->kb_index] = value;
	return 0;
}

int ioctl(int fd, unsigned long request, ...)
{
	va_list rest;
	va_start(rest, request);
	void *data = va_arg(rest, void *);
	va_end(rest);
	(void)fd;

	switch (request) {
	case KDGKBTYPE:
		*(char *)data = KB_101;
		return 0;
	case KDGETMODE:
		*(int *)data = KD_TEXT;
		return 0;
	case KDGKBMODE:
		*(int *)data = K_UNICODE;
		return 0;
	case KDGKBMETA:
		*(int *)data = K_ESCPREFIX;
		return 0;
	case KDSKBMODE:
		return 0;
	case KDGKBENT: {
		struct kbentry *entry = data;
		if (console()->has[entry->kb_table])
			entry->kb_value = console()->key[entry->kb_table][entry->kb_index];
		else
			entry->kb_value = entry->kb_index ? K_HOLE : K_NOSUCHMAP;
		return 0;
	}
	case KDSKBENT:
		return set_key(data);
	case KDGKBDIACRUC:
		memcpy(data, &console()->combinations, sizeof(struct kbdiacrsuc));
		return 0;
	case KDSKBDIACRUC: {
		struct kbdiacrsuc *all = data;
		set_combinations(all->kbdiacruc, all->kb_cnt);
		return 0;
	}
	case KDSKBDIACR: {
		struct kbdiacrs *all = data;
		struct kbdiacruc wide[256];
		for (unsigned int i = 0; i < all->kb_cnt; i++)
			wide[i] = (struct kbdiacruc){ all->kbdiacr[i].diacr, all->kbdiacr[i].base, all->kbdiacr[i].result };
		set_combinations(wide, all->kb_cnt);
		return 0;
	}
	case KDGKBSENT: {
		struct kbsentry *entry = data;
		strcpy((char *)entry->kb_string, (char *)console()->string[entry->kb_func]);
		return 0;
	}
	case KDSKBSENT: {
		struct kbsentry *entry = data;
		memcpy(console()->string[entry->kb_func], entry->kb_string, sizeof console()->string[0]);
		return 0;
	}
	}
	errno = ENOTTY;
	return -1;
}

int isatty(int fd)
{
	(void)fd;
	return 1;
}
