#define _GNU_SOURCE
#include <stdio.h>
#include <stdlib.h>
#include <stdint.h>
#include <string.h>
#include <unistd.h>
#include <fcntl.h>
#include <time.h>
#include <errno.h>

#define RBUF (1<<20)

typedef struct { unsigned long long off_mb; uint64_t hash; } Exp;

static uint64_t fnv_buf(void *buf, size_t n, uint64_t h) {
    uint64_t *w = (uint64_t *)buf;
    size_t nw = n / 8;
    for (size_t i = 0; i < nw; i++) h = (h ^ w[i]) * 1099511628211ULL;
    for (size_t i = nw * 8; i < n; i++) h = (h ^ ((unsigned char *)buf)[i]) * 1099511628211ULL;
    return h;
}

static int read_chunk_hash(int fd, unsigned long long off, unsigned long long len, uint64_t *out) {
    void *buf = NULL;
    if (posix_memalign(&buf, 4096, RBUF)) return -1;
    uint64_t h = 1469598103934665603ULL;
    unsigned long long done = 0;
    while (done < len) {
        size_t want = RBUF;
        if (len - done < want) want = len - done;
        ssize_t n = pread(fd, buf, want, off + done);
        if (n <= 0) { free(buf); return -1; }
        h = fnv_buf(buf, n, h);
        done += n;
    }
    free(buf); *out = h; return 0;
}

static int cmp_exp(const void *a, const void *b) {
    const Exp *x = a, *y = b;
    return x->off_mb < y->off_mb ? -1 : x->off_mb > y->off_mb;
}

int main(int argc, char **argv) {
    if (argc < 5) { fprintf(stderr, "usage: %s <dev> <off_mb> <cnt_mb> <expfile> [direct]\n", argv[0]); return 1; }
    const char *dev = argv[1];
    unsigned long long off = strtoull(argv[2], 0, 0) << 20;
    unsigned long long cnt = strtoull(argv[3], 0, 0) << 20;
    const char *expf = argv[4];
    int direct = argc > 5 && atoi(argv[5]) ? 1 : 0;

    static Exp ex[4096]; int ne = 0;
    FILE *f = fopen(expf, "r");
    if (!f) { perror("expfile"); return 2; }
    char line[256];
    while (fgets(line, sizeof line, f)) {
        unsigned long long o; unsigned long long h;
        if (sscanf(line, "%llu %llx", &o, &h) == 2 && ne < 4096) {
            ex[ne].off_mb = o; ex[ne].hash = h; ne++;
        }
    }
    fclose(f);
    qsort(ex, ne, sizeof(Exp), cmp_exp);
    fprintf(stderr, "exp entries=%d, reading %s off=%lluMB cnt=%lluMB direct=%d\n",
            ne, dev, off >> 20, cnt >> 20, direct);

    int flags = O_RDONLY | (direct ? O_DIRECT : 0);
    int fd = open(dev, flags);
    if (fd < 0) { perror("open"); return 3; }
    int fdd = open(dev, O_RDONLY | O_DIRECT);
    if (fdd < 0) { perror("open direct"); }

    void *buf = NULL;
    if (posix_memalign(&buf, 4096, RBUF)) return 4;
    if (lseek(fd, off, SEEK_SET) != (off_t)off) { perror("lseek"); }

    unsigned long long done = 0, seg_start = 0;
    int bad = 0, total = 0;
    struct timespec t0, t1; clock_gettime(CLOCK_MONOTONIC, &t0);
    uint64_t h = 1469598103934665603ULL;
    while (done < cnt) {
        size_t want = RBUF;
        if (cnt - done < want) want = cnt - done;
        ssize_t n = read(fd, buf, want);
        if (n <= 0) { perror("read"); break; }
        h = fnv_buf(buf, n, h);
        done += n;
        if (done - seg_start >= (4ULL << 20) || done == cnt) {
            unsigned long long smb = seg_start >> 20;
            uint64_t exp = 0; int found = 0;
            for (int i = 0; i < ne; i++) if (ex[i].off_mb == smb) { exp = ex[i].hash; found = 1; break; }
            total++;
            if (found && h != exp) {
                bad++;
                if (bad <= 5) {
                    printf("BAD off_mb=%llu got=%016llx exp=%016llx\n", smb,
                           (unsigned long long)h, (unsigned long long)exp);
                    // Re-read same chunk buffered (fresh pread)
                    uint64_t h1 = 0, h2 = 0;
                    int r1 = read_chunk_hash(fd, off + seg_start, done - seg_start, &h1);
                    int r2 = fdd >= 0 ? read_chunk_hash(fdd, off + seg_start, done - seg_start, &h2) : -9;
                    printf("  REREAD buf rc=%d hash=%016llx  direct rc=%d hash=%016llx\n",
                           r1, (unsigned long long)h1, r2, (unsigned long long)h2);
                    // dump first differing 4K page between buffered and direct
                    if (fdd >= 0 && bad == 1) {
                        void *pb, *pd;
                        if (!posix_memalign(&pb, 4096, 4096) && !posix_memalign(&pd, 4096, 4096)) {
                            for (unsigned long long po = 0; po < (done - seg_start); po += 4096) {
                                pread(fd, pb, 4096, off + seg_start + po);
                                pread(fdd, pd, 4096, off + seg_start + po);
                                if (memcmp(pb, pd, 4096)) {
                                    printf("  DIFF page off_mb=%llu+%llu\n", smb, po >> 10);
                                    printf("   buf:"); for (int k=0;k<32;k++) printf(" %02x", ((unsigned char*)pb)[k]); printf("\n");
                                    printf("   dir:"); for (int k=0;k<32;k++) printf(" %02x", ((unsigned char*)pd)[k]); printf("\n");
                                    int nd=0; for (int k=0;k<4096;k++) if (((unsigned char*)pb)[k]!=((unsigned char*)pd)[k]) nd++;
                                    printf("   diffbytes=%d\n", nd);
                                    break;
                                }
                            }
                            free(pb); free(pd);
                        }
                    }
                    fflush(stdout);
                }
            }
            seg_start = done; h = 1469598103934665603ULL;
        }
    }
    clock_gettime(CLOCK_MONOTONIC, &t1);
    printf("RESULT total=%d bad=%d bytes=%llu sec=%.2f direct=%d\n", total, bad, done,
           (t1.tv_sec - t0.tv_sec) + (t1.tv_nsec - t0.tv_nsec) / 1e9, direct);
    printf("RESULT total=%d bad=%d bytes=%llu sec=%.2f direct=%d\n", total, bad, done,
           (t1.tv_sec - t0.tv_sec) + (t1.tv_nsec - t0.tv_nsec) / 1e9, direct);
    return bad ? 1 : 0;
}
