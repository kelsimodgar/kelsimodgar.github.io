/* Adds missing fake licenses for installed FPKG packages (base app.pkg,
 * update patch.pkg and add-on ac.pkg), so DLC and updated games work
 * without a reinstall. Based on EchoStretch/kstuff-ng PR #114. */
#include <dirent.h>
#include <errno.h>
#include <fcntl.h>
#include <pthread.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <time.h>
#include <unistd.h>
#include <ps5/klog.h>
#include "BearSSL/inc/bearssl_block.h"
#include "BearSSL/inc/bearssl_hash.h"
#include "../../include/utils.h"
#include "fpkg_manager.h"
#include "fpkg_license.h"
#include "sha3_256.h"

/* Licenses stay on the internal drive wherever the package is. */
#define LICENSE_DIR "/user/license"

/* User areas that can hold installed fake packages. Missing paths are skipped. */
static const char* const user_roots[] = {
    "/user",
    "/mnt/ext0/user",
    "/mnt/ext1/user",
    "/mnt/ext2/user",
    "/mnt/ext3/user",
    "/mnt/usb0/user",
    "/mnt/usb1/user",
    "/mnt/usb2/user",
    "/mnt/usb3/user",
};
#define USER_ROOT_COUNT (sizeof(user_roots) / sizeof(user_roots[0]))

enum {
    HASH_SIZE = 32,
    CONTENT_ID_SIZE = 36,
    CONTENT_ID_FIELD = 48,
    SERVICE_SIZE = 19, /* "UP0000-CUSA00000_00" */
    LABEL_OFFSET = 20,
    LABEL_SIZE = 16,

    CNT_HEADER_SIZE = 0x64,
    CNT_ENTRY_SIZE = 32,
    CNT_MAX_ENTRIES = 1024,
    CNT_ENTRY_LICENSE = 0x400,

    RIF_SIZE = 0x400,
    RIF_END_TIMESTAMP = 0x18,
    RIF_CONTENT_ID = 0x20,
    RIF_TYPE = 0x50,
    RIF_TYPE_DEBUG = 2,
    RIF_IV = 0x260,
    RIF_IV_SIZE = 16,
    RIF_SECRET = 0x270,
    RIF_SECRET_SIZE = 0x90,

    INDEX_HEADER_SIZE = 0x20,
    INDEX_ENTRY_SIZE = 0x30,
    INDEX_MAX_ENTRIES = 4096,
    SERVICE_FIELD_INDEX = 9,
    SERVICE_FIELD_STORE = 4,

    PATH_SIZE = 1024,
};

struct package {
    int fd;
    uint64_t cnt;
    void (*hash)(uint8_t out[HASH_SIZE], const uint8_t* data, size_t size);
    uint8_t header[CNT_HEADER_SIZE];
    char content_id[CONTENT_ID_FIELD]; /* zero padded */
};

struct buffer {
    uint8_t* data;
    size_t size;
};

static uint32_t load_be32(const uint8_t* p)
{
    return (uint32_t)p[0] << 24 | (uint32_t)p[1] << 16 | (uint32_t)p[2] << 8 | p[3];
}

static uint64_t load_le64(const uint8_t* p)
{
    uint64_t value;
    memcpy(&value, p, sizeof(value));
    return value;
}

static void sha256(uint8_t out[HASH_SIZE], const uint8_t* data, size_t size)
{
    br_sha256_context ctx;
    br_sha256_init(&ctx);
    br_sha256_update(&ctx, data, size);
    br_sha256_out(&ctx, out);
}

static int read_at(int fd, uint64_t offset, void* out, size_t size)
{
    if(offset > INT64_MAX - size)
        return -1;
    for(size_t done = 0; done < size;)
    {
        ssize_t got = pread(fd, (uint8_t*)out + done, size - done, (off_t)(offset + done));
        if(got <= 0)
            return -1;
        done += (size_t)got;
    }
    return 0;
}

/* The service part of a content ID becomes a file name, so nothing but the
 * characters Sony uses may get through. */
static int content_id_valid(const uint8_t* id)
{
    for(size_t i = 0; i < CONTENT_ID_SIZE; i++)
    {
        int separator = i == 6 || i == SERVICE_SIZE ? '-' : i == 16 ? '_' : 0;
        if(separator ? id[i] != separator
                     : !((id[i] >= 'A' && id[i] <= 'Z') || (id[i] >= '0' && id[i] <= '9')))
            return 0;
    }
    return 1;
}

static int package_open(struct package* pkg, const char* path)
{
    uint8_t head[0x60];
    pkg->fd = open(path, O_RDONLY);
    if(pkg->fd < 0)
        return -1;
    if(read_at(pkg->fd, 0, head, sizeof(head)))
        goto fail;
    if(!memcmp(head, "\x7f" "FIH", 4))
    {
        pkg->cnt = load_le64(head + 0x58);
        pkg->hash = sha3_256;
    }
    else
    {
        pkg->cnt = 0;
        pkg->hash = sha256;
    }
    if(read_at(pkg->fd, pkg->cnt, pkg->header, sizeof(pkg->header))
    || memcmp(pkg->header, "\x7f" "CNT", 4) || !content_id_valid(pkg->header + 0x40))
        goto fail;
    memset(pkg->content_id, 0, sizeof(pkg->content_id));
    memcpy(pkg->content_id, pkg->header + 0x40, CONTENT_ID_SIZE);
    return 0;

fail:
    close(pkg->fd);
    return -1;
}

/* An entry is encrypted with a key made from the package's passcode, which is
 * 32 zeros in an FPKG. */
static void entry_key(const struct package* pkg, const uint8_t meta[CNT_ENTRY_SIZE],
                      uint8_t iv_key[HASH_SIZE])
{
    uint8_t index[4] = {0, 0, 0, (load_be32(meta + 12) >> 12) & 0xf};
    uint8_t seed[HASH_SIZE * 2 + 32], data[CNT_ENTRY_SIZE + HASH_SIZE];
    pkg->hash(seed, index, sizeof(index));
    pkg->hash(seed + HASH_SIZE, (const uint8_t*)pkg->content_id, CONTENT_ID_FIELD);
    memset(seed + HASH_SIZE * 2, '0', 32);
    memcpy(data, meta, CNT_ENTRY_SIZE);
    pkg->hash(data + CNT_ENTRY_SIZE, seed, sizeof(seed));
    pkg->hash(iv_key, data, sizeof(data));
}

/* The test npdrm.c uses to tell a fake license from a real one, and the
 * license has to be for this package. */
static int rif_is_fake(const struct package* pkg, const uint8_t rif[RIF_SIZE])
{
    uint8_t digest[HASH_SIZE];
    sha256(digest, rif + RIF_CONTENT_ID, CONTENT_ID_FIELD);
    return !memcmp(rif, "RIF", 4)
        && !memcmp(rif + RIF_CONTENT_ID, pkg->content_id, CONTENT_ID_FIELD)
        && rif[RIF_TYPE] == RIF_TYPE_DEBUG && rif[RIF_TYPE + 1] == 0
        && !memcmp(rif + RIF_IV, digest, RIF_IV_SIZE);
}

/* Same debug key as the NPDRM code. */
static const uint8_t rif_debug_key[16] = {
    0x96, 0xC2, 0x26, 0x8D, 0x69, 0x26, 0x1C, 0x8B,
    0x1E, 0x3B, 0x6B, 0xFF, 0x2F, 0xE0, 0x4E, 0x12,
};

/* Builds a debug licence from a content ID when the installed package has no
 * readable fake licence. The NPDRM verify path in npdrm.c accepts a debug RIF
 * and reports no end time; the content key area stays zero. */
static void build_fallback_rif(const uint8_t content_id[CONTENT_ID_FIELD], uint8_t rif[RIF_SIZE])
{
    uint8_t digest[HASH_SIZE], iv[RIF_IV_SIZE], secret[RIF_SECRET_SIZE] = {0};
    sha256(digest, content_id, CONTENT_ID_FIELD);
    memset(rif, 0, RIF_SIZE);
    memcpy(rif, "RIF", 3);
    rif[4] = 1; /* version 1, little-endian */
    memcpy(rif + RIF_CONTENT_ID, content_id, CONTENT_ID_FIELD);
    rif[RIF_TYPE] = RIF_TYPE_DEBUG;
    const uint64_t end_time = 0x7fffffffffffffffULL;
    memcpy(rif + RIF_END_TIMESTAMP, &end_time, sizeof(end_time));
    memcpy(rif + RIF_IV, digest, RIF_IV_SIZE);
    memcpy(secret, digest + RIF_IV_SIZE, RIF_IV_SIZE);
    memcpy(iv, digest, RIF_IV_SIZE);
    br_aes_ct64_cbcenc_keys aes;
    br_aes_ct64_cbcenc_init(&aes, rif_debug_key, sizeof(rif_debug_key));
    br_aes_ct64_cbcenc_run(&aes, iv, secret, sizeof(secret));
    memcpy(rif + RIF_SECRET, secret, sizeof(secret));
}

/* Returns 0 when the package holds a good fake RIF. On failure, *saw_debug is
 * 1 when a licence entry was a debug RIF that did not pass the checks. */
static int package_read_fake_rif(const struct package* pkg, uint8_t rif[RIF_SIZE], int* saw_debug)
{
    uint32_t count = load_be32(pkg->header + 0x10);
    uint32_t table = load_be32(pkg->header + 0x18);
    if(count > CNT_MAX_ENTRIES)
        return -1;
    for(uint32_t i = 0; i < count; i++)
    {
        uint8_t meta[CNT_ENTRY_SIZE], iv_key[HASH_SIZE];
        if(read_at(pkg->fd, pkg->cnt + table + (uint64_t)i * CNT_ENTRY_SIZE, meta, sizeof(meta)))
            return -1;
        if(load_be32(meta) != CNT_ENTRY_LICENSE)
            continue;
        if(load_be32(meta + 20) != RIF_SIZE
        || read_at(pkg->fd, pkg->cnt + load_be32(meta + 16), rif, RIF_SIZE))
            continue;
        entry_key(pkg, meta, iv_key);
        br_aes_ct64_cbcdec_keys aes;
        br_aes_ct64_cbcdec_init(&aes, iv_key + 16, 16);
        br_aes_ct64_cbcdec_run(&aes, iv_key, rif, RIF_SIZE);
        if(rif_is_fake(pkg, rif))
            return 0;
        if(saw_debug && !memcmp(rif, "RIF", 4)
        && rif[RIF_TYPE] == RIF_TYPE_DEBUG && rif[RIF_TYPE + 1] == 0)
            *saw_debug = 1;
    }
    return -1;
}

/* Title ID from a content ID: UP0000-CUSA12345_00-... -> CUSA12345. */
static void title_id_from_package(const struct package* pkg, char title[10])
{
    memcpy(title, pkg->content_id + 7, 9);
    title[9] = 0;
}

/* 1 = fake FPKG, 0 = package opened but it has no fake licence,
 * -1 = package missing or unreadable. */
static int package_fake_state(const char* path, char title[10])
{
    struct package pkg;
    uint8_t rif[RIF_SIZE];
    if(package_open(&pkg, path))
        return -1;
    if(title)
        title_id_from_package(&pkg, title);
    int fake = !package_read_fake_rif(&pkg, rif, NULL);
    close(pkg.fd);
    return fake;
}

/* Leaves room for extra bytes after the content.  Returns 1 if there is no such
 * file and -1 on any other error; the caller frees out->data in every case. */
static int read_file(const char* path, size_t max, size_t extra, struct buffer* out)
{
    struct stat st;
    int result = -1;
    int fd = open(path, O_RDONLY);
    if(fd < 0)
        return errno == ENOENT ? 1 : -1;
    if(!fstat(fd, &st) && (uint64_t)st.st_size <= max)
    {
        out->size = (size_t)st.st_size;
        out->data = malloc(out->size + extra);
        if(out->data)
            result = read_at(fd, 0, out->data, out->size);
    }
    close(fd);
    return result;
}

/* Replaces the file in one step, so a crash leaves the old or the new one.
 * Syncing the directory keeps a later replacement from reaching the disk first. */
static int write_file(const char* path, const struct buffer* content)
{
    static const char tmp[] = LICENSE_DIR "/kstuff.tmp";
    int fd = open(tmp, O_WRONLY | O_CREAT | O_TRUNC, 0770);
    if(fd < 0)
        return -1;
    size_t done = 0;
    while(done < content->size)
    {
        ssize_t put = write(fd, content->data + done, content->size - done);
        if(put <= 0)
            break;
        done += (size_t)put;
    }
    int failed = 0;
    if(done != content->size)
    {
        errno = EIO;
        failed = 1;
    }
    else if(fchmod(fd, 0770) || fsync(fd))
        failed = 1;
    if(close(fd) && !failed)
        failed = 1;
    if(!failed && rename(tmp, path))
        failed = 1;
    if(failed)
    {
        int saved = errno;
        unlink(tmp);
        errno = saved;
        return -1;
    }
    fd = open(LICENSE_DIR, O_RDONLY | O_DIRECTORY);
    if(fd >= 0)
    {
        fsync(fd);
        close(fd);
    }
    return 0;
}

static void header_init(struct buffer* file, size_t size, const char* magic,
                        size_t service_offset, const char* content_id)
{
    memset(file->data, 0, size);
    memcpy(file->data, magic, 4);
    memcpy(file->data + service_offset, content_id, SERVICE_SIZE);
    file->size = size;
}

/* True when the file is a licence index for this content service. */
static int index_own(const struct buffer* index, const char* content_id)
{
    return index->size >= INDEX_HEADER_SIZE
        && !memcmp(index->data, "ridx", 4)
        && !memcmp(index->data + SERVICE_FIELD_INDEX, content_id, SERVICE_SIZE);
}

static int index_valid(const struct buffer* index, const char* content_id)
{
    uint32_t count;
    if(!index_own(index, content_id))
        return 0;
    memcpy(&count, index->data + 4, sizeof(count));
    return count <= INDEX_MAX_ENTRIES
        && index->size == INDEX_HEADER_SIZE + (size_t)count * INDEX_ENTRY_SIZE
        && index->data[8] == 1;
}

static uint8_t* index_find(struct buffer* index, const char* label)
{
    for(size_t at = INDEX_HEADER_SIZE; at < index->size; at += INDEX_ENTRY_SIZE)
        if(!memcmp(index->data + at, label, LABEL_SIZE))
            return index->data + at;
    return NULL;
}

static int index_has_room(const struct buffer* index)
{
    uint32_t count;
    memcpy(&count, index->data + 4, sizeof(count));
    return count < INDEX_MAX_ENTRIES;
}

static int store_valid(const struct buffer* store, const char* content_id)
{
    return store->size >= RIF_SIZE && store->size % RIF_SIZE == 0
        && !memcmp(store->data, "rifa", 4)
        && !memcmp(store->data + SERVICE_FIELD_STORE, content_id, SERVICE_SIZE);
}

static void index_append(struct buffer* index, const char* label, uint64_t offset)
{
    const uint64_t fields[4] = {offset, RIF_SIZE, 1, 0};
    uint32_t count;
    memcpy(index->data + index->size, label, LABEL_SIZE);
    memcpy(index->data + index->size + LABEL_SIZE, fields, sizeof(fields));
    index->size += INDEX_ENTRY_SIZE;
    memcpy(&count, index->data + 4, sizeof(count));
    count++;
    memcpy(index->data + 4, &count, sizeof(count));
}

/* Returns 1 if the package's license was added or repaired, 0 if there is
 * nothing to do. */
static int repair_package(const char* path)
{
    const size_t index_max = INDEX_HEADER_SIZE + (size_t)INDEX_MAX_ENTRIES * INDEX_ENTRY_SIZE;
    const size_t store_max = (size_t)(INDEX_MAX_ENTRIES + 1) * RIF_SIZE;
    char index_path[64], store_path[64];
    struct buffer index = {0}, store = {0};
    struct package pkg;
    uint8_t rif[RIF_SIZE];
    int result = 0;
    int rebuild = 0;
    int fallback = 0;
    int saw_debug = 0;

    if(package_open(&pkg, path))
        return 0;
    const char* label = pkg.content_id + LABEL_OFFSET;
    snprintf(index_path, sizeof(index_path), LICENSE_DIR "/fake%.*s.idx", SERVICE_SIZE, pkg.content_id);
    snprintf(store_path, sizeof(store_path), LICENSE_DIR "/fake%.*s.rif", SERVICE_SIZE, pkg.content_id);

    const int index_error = read_file(index_path, index_max, INDEX_ENTRY_SIZE, &index);
    if(!index_error && index_valid(&index, pkg.content_id))
    {
        if(read_file(store_path, store_max, RIF_SIZE, &store) || !store_valid(&store, pkg.content_id))
        {
            /* The index belongs to this package, but the license store is
             * missing or bad. Rebuild both below from the package. */
            rebuild = 1;
            free(store.data);
            memset(&store, 0, sizeof(store));
        }
        else
        {
            uint8_t* entry = index_find(&index, label);
            if(entry)
            {
                uint64_t offset = load_le64(entry + LABEL_SIZE);
                uint64_t size = load_le64(entry + LABEL_SIZE + 8);
                if(size == RIF_SIZE && offset >= RIF_SIZE && offset <= store.size - RIF_SIZE
                   && rif_is_fake(&pkg, store.data + offset))
                    goto out;
                /* The index names this package, but its RIF is missing or
                 * wrong. Add a good RIF and point the existing entry at it. */
                if(package_read_fake_rif(&pkg, rif, &saw_debug))
                {
                    if(!saw_debug)
                        goto out;
                    build_fallback_rif((const uint8_t*)pkg.content_id, rif);
                    fallback = 1;
                }
                if(store.size + RIF_SIZE > store_max)
                {
                    klog_printf("kstuff-ng: license: %s has no free license slot; left alone\n", pkg.content_id);
                    goto out;
                }
                uint64_t new_offset = store.size;
                uint64_t new_size = RIF_SIZE;
                memcpy(store.data + store.size, rif, RIF_SIZE);
                store.size += RIF_SIZE;
                memcpy(entry + LABEL_SIZE, &new_offset, sizeof(new_offset));
                memcpy(entry + LABEL_SIZE + 8, &new_size, sizeof(new_size));
                if(write_file(store_path, &store) || write_file(index_path, &index))
                {
                    klog_printf("kstuff-ng: license: cannot repair %s (errno %d)\n", pkg.content_id, errno);
                    goto out;
                }
                klog_printf("kstuff-ng: license: %s %s\n",
                            fallback ? "fallback licence for" : "repaired", pkg.content_id);
                result = 1;
                goto out;
            }
        }
    }
    else if(index_error != 1)
    {
        /* No usable index: 1 means the file is missing (start fresh); any
         * other value means the index for this content service is bad. */
        rebuild = 1;
    }

    if(package_read_fake_rif(&pkg, rif, &saw_debug))
    {
        if(!rebuild && !saw_debug)
            goto out;
        build_fallback_rif((const uint8_t*)pkg.content_id, rif);
        fallback = 1;
    }

    if(rebuild || index_error > 0)
    {
        /* No usable pair yet, so start over. Other labels of this content
         * service are added again when their packages are checked. */
        free(index.data);
        free(store.data);
        index = (struct buffer){0};
        store = (struct buffer){0};
        index.data = malloc(INDEX_HEADER_SIZE + INDEX_ENTRY_SIZE);
        store.data = malloc(RIF_SIZE * 2);
        if(!index.data || !store.data)
            goto out;
        header_init(&index, INDEX_HEADER_SIZE, "ridx", SERVICE_FIELD_INDEX, pkg.content_id);
        index.data[8] = 1;
        header_init(&store, RIF_SIZE, "rifa", SERVICE_FIELD_STORE, pkg.content_id);
    }
    else if(!index_has_room(&index) || store.size + RIF_SIZE > store_max)
    {
        klog_printf("kstuff-ng: license: %s has no free license slot; left alone\n", pkg.content_id);
        goto out;
    }

    index_append(&index, label, store.size);
    memcpy(store.data + store.size, rif, RIF_SIZE);
    store.size += RIF_SIZE;
    /* The index goes last, so it never names a license that is not there. */
    if(write_file(store_path, &store) || write_file(index_path, &index))
    {
        klog_printf("kstuff-ng: license: cannot %s %s (errno %d)\n",
                    fallback ? "make fallback licence for" : rebuild ? "repair" : "add",
                    pkg.content_id, errno);
        goto out;
    }
    klog_printf("kstuff-ng: license: %s %s\n",
                fallback ? "fallback licence for" :
                rebuild ? "repaired" : "added", pkg.content_id);
    result = 1;

out:
    free(index.data);
    free(store.data);
    close(pkg.fd);
    return result;
}

/* Repairs every package named file that is depth directories below dir. */
static unsigned repair_tree(const char* dir, const char* file, unsigned depth)
{
    char path[PATH_SIZE];
    unsigned added = 0;
    if(!depth)
    {
        snprintf(path, sizeof(path), "%s/%s", dir, file);
        return (unsigned)repair_package(path);
    }
    DIR* handle = opendir(dir);
    if(!handle)
        return 0;
    for(struct dirent* entry; (entry = readdir(handle));)
    {
        if(entry->d_name[0] == '.')
            continue;
        snprintf(path, sizeof(path), "%s/%s", dir, entry->d_name);
        added += repair_tree(path, file, depth - 1);
    }
    closedir(handle);
    return added;
}

/* Updates live under /user/patch/<title>/patch.pkg. Base games, updates and
 * add-ons of one title share the fake<service>.rif/.idx pair. */
unsigned fpkg_license_repair(void)
{
    static const struct { const char* sub; const char* file; unsigned depth; } kinds[] = {
        { "app", "app.pkg", 1 },
        { "patch", "patch.pkg", 1 },
        { "addcont", "ac.pkg", 2 },
    };
    char dir[PATH_SIZE];
    unsigned added = 0;
    for(size_t i = 0; i < USER_ROOT_COUNT; i++)
    {
        for(size_t k = 0; k < sizeof(kinds) / sizeof(kinds[0]); k++)
        {
            int len = snprintf(dir, sizeof(dir), "%s/%s", user_roots[i], kinds[k].sub);
            if(len > 0 && (size_t)len < sizeof(dir))
                added += repair_tree(dir, kinds[k].file, kinds[k].depth);
        }
    }
    return added;
}

#define UPDATE_TITLE_SIZE 10
#define UPDATE_REPORT_MAX 4

static uint64_t hash_mix(uint64_t hash, uint64_t value)
{
    hash ^= value;
    return hash * 1099511628211ULL;
}

/* Finds fake bases that have an update package which is not a fake FPKG.
 * Such an update is usually an official Sony update and cannot run on the
 * fake base. */
static unsigned audit_user_root(const char* root,
                                char issues[UPDATE_REPORT_MAX][UPDATE_TITLE_SIZE],
                                unsigned found)
{
    char dir[PATH_SIZE], path[PATH_SIZE];
    int len = snprintf(dir, sizeof(dir), "%s/app", root);
    if(len < 0 || (size_t)len >= sizeof(dir))
        return found;
    DIR* handle = opendir(dir);
    if(!handle)
        return found;
    for(struct dirent* entry; (entry = readdir(handle));)
    {
        if(entry->d_name[0] == '.')
            continue;
        char title[UPDATE_TITLE_SIZE];
        len = snprintf(path, sizeof(path), "%s/%s/app.pkg", dir, entry->d_name);
        if(len < 0 || (size_t)len >= sizeof(path) || package_fake_state(path, title) != 1)
            continue;
        len = snprintf(path, sizeof(path), "%s/patch/%s/patch.pkg", root, entry->d_name);
        if(len < 0 || (size_t)len >= sizeof(path) || package_fake_state(path, NULL) != 0)
            continue;
        if(found < UPDATE_REPORT_MAX)
            memcpy(issues[found], title, UPDATE_TITLE_SIZE);
        found++;
    }
    closedir(handle);
    return found;
}

unsigned fpkg_update_audit(void)
{
    static uint64_t last_hash;
    static unsigned last_found;
    static int last_valid;
    char issues[UPDATE_REPORT_MAX][UPDATE_TITLE_SIZE];
    unsigned found = 0;
    uint64_t hash = 1469598103934665603ULL;

    for(size_t i = 0; i < USER_ROOT_COUNT; i++)
        found = audit_user_root(user_roots[i], issues, found);
    if(!found)
    {
        last_valid = 0;
        return 0;
    }

    unsigned reported = found < UPDATE_REPORT_MAX ? found : UPDATE_REPORT_MAX;
    for(unsigned i = 0; i < reported; i++)
    {
        for(const unsigned char* p = (const unsigned char*)issues[i]; *p; p++)
            hash = hash_mix(hash, *p);
        hash = hash_mix(hash, '\n');
    }
    if(last_valid && hash == last_hash && found == last_found)
        return found;
    last_valid = 1;
    last_hash = hash;
    last_found = found;

    for(unsigned i = 0; i < reported; i++)
        klog_printf("kstuff-ng: update: %s has a non-FPKG update; delete it and use a fake update\n",
                    issues[i]);
    if(found == 1)
        notify("Update problem on %s. Delete the update and use a fake one.", issues[0]);
    else
        notify("Update problems on %s and %u more. Delete those updates and use fake ones.",
               issues[0], found - 1);
    return found;
}

static uint64_t watch_now_ms(void)
{
    struct timespec now;
    clock_gettime(CLOCK_MONOTONIC, &now);
    return (uint64_t)now.tv_sec * 1000 + (uint64_t)now.tv_nsec / 1000000;
}

static uint64_t watch_hash_path(uint64_t hash, const char* path, unsigned depth)
{
    struct stat st;
    if(stat(path, &st))
        return hash_mix(hash, 0x9e3779b97f4a7c15ULL);
    hash = hash_mix(hash, (uint64_t)st.st_ino);
    hash = hash_mix(hash, (uint64_t)st.st_size);
    hash = hash_mix(hash, (uint64_t)st.st_mtime);
    hash = hash_mix(hash, (uint64_t)st.st_ctime);
    if(!depth)
        return hash;
    DIR* handle = opendir(path);
    if(!handle)
        return hash;
    for(struct dirent* entry; (entry = readdir(handle));)
    {
        if(entry->d_name[0] == '.')
            continue;
        char child[PATH_SIZE];
        int len = snprintf(child, sizeof(child), "%s/%s", path, entry->d_name);
        if(len > 0 && (size_t)len < sizeof(child))
            hash = watch_hash_path(hash, child, depth - 1);
    }
    closedir(handle);
    return hash;
}

static uint64_t watch_snapshot(void)
{
    static const char* const trees[] = { "/user/appmeta" };
    static const char* const subs[] = { "app", "patch", "addcont" };
    static const char* const files[] = { "/system_data/priv/mms/app.db", "/system_data/priv/mms/app.db-wal" };
    char tree[PATH_SIZE];
    uint64_t hash = 1469598103934665603ULL;
    for(size_t i = 0; i < USER_ROOT_COUNT; i++)
    {
        for(size_t k = 0; k < sizeof(subs) / sizeof(subs[0]); k++)
        {
            int len = snprintf(tree, sizeof(tree), "%s/%s", user_roots[i], subs[k]);
            if(len > 0 && (size_t)len < sizeof(tree))
                hash = watch_hash_path(hash, tree, 1);
        }
    }
    for(size_t i = 0; i < sizeof(trees) / sizeof(trees[0]); i++)
        hash = watch_hash_path(hash, trees[i], 1);
    for(size_t i = 0; i < sizeof(files) / sizeof(files[0]); i++)
        hash = watch_hash_path(hash, files[i], 0);
    return hash;
}

/* Rechecks the installed packages a few seconds after an install, so a
 * missing licence is restored without loading kstuff again. */
static void* update_watch_thread(void* arg)
{
    (void)arg;
    int settled = 1;
    uint64_t last = watch_snapshot();
    uint64_t changed_ms = 0;
    for(;;)
    {
        usleep(2000000);
        if(fpkg_manager_shutting_down())
            continue;
        uint64_t snapshot = watch_snapshot();
        uint64_t now = watch_now_ms();
        if(snapshot != last)
        {
            last = snapshot;
            changed_ms = now;
            settled = 0;
            continue;
        }
        if(settled || now - changed_ms < 4000)
            continue;
        settled = 1;
        unsigned added = fpkg_license_repair();
        klog_printf("kstuff-ng: update: recheck added %u license(s)\n", added);
        if(added)
            notify("Restored %u missing FPKG license%s. Updated games and DLC should work now.",
                   added, added == 1 ? "" : "s");
        (void)fpkg_update_audit();
    }
    return NULL;
}

int fpkg_update_watch_start(void)
{
    pthread_t thread;
    int ret = pthread_create(&thread, NULL, update_watch_thread, NULL);
    if(ret != 0)
    {
        klog_printf("kstuff-ng: update: watch start failed (%d)\n", ret);
        return -1;
    }
    pthread_detach(thread);
    return 0;
}
