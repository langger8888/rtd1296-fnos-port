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

static uint64_t fnv_buf(void *buf, size_t n, uint64_t h) {
    uint64_t *w = (uint64_t *)buf;
    size_t nw = n / 8;
    for (size_t i = 0; i < nw; i++) h = (h ^ w[i]) * 1099511628211ULL;
    for (size_t i = nw * 8; i < n; i++) h = (h ^ ((unsigned char *)buf)[i]) * 1099511628211ULL;
    return h;
}

int main(int argc, char **argv) {
    if (argc < 4) { fprintf(stderr, "usage: %s <dev> <off_mb> <cnt_mb>\n", argv[0]); return 1; }
    const char *dev = argv[1];
    unsigned long long off = strtoull(argv[2], 0, 0) << 20;
    unsigned long long cnt = strtoull(argv[3], 0, 0) << 20;
    int fb = open(dev, O_RDONLY);
    int fd = open(dev, O_RDONLY | O_DIRECT);
    if (fb < 0 || fd < 0) { perror("open"); return 2; }
    void *bb, *db;
    if (posix_memalign(&bb, 4096, RBUF) || posix_memalign(&db, 4096, RBUF)) return 3;
    unsigned long long done = 0, seg_start = 0;
    int bad = 0, total = 0;
    uint64_t hb = 1469598103934665603ULL, hd = 1469598103934665603ULL;
    struct timespec t0, t1; clock_gettime(CLOCK_MONOTONIC, &t0);
    while (done < cnt) {
        size_t want = RBUF;
        if (cnt - done < want) want = cnt - done;
        ssize_t n1 = pread(fb, bb, want, off + done);
        ssize_t n2 = pread(fd, db, want, off + done);
        if (n1 <= 0 || n2 <= 0) { fprintf(stderr, "read fail n1=%zd n2=%zd at %llu\n", n1, n2, done); break; }
        hb = fnv_buf(bb, n1, hb);
        hd = fnv_buf(db, n2, hd);
        done += n1;
        if (done - seg_start >= (4ULL << 20) || done == cnt) {
            total++;
            if (hb != hd) {
                bad++;
                if (bad <= 8) {
                    unsigned long long aoff = off + seg_start;
                    // find first differing 4K page
                    for (unsigned long long po = 0; po < done - seg_start; po += 4096) {
                        pread(fb, bb, 4096, aoff + po);
                        pread(fd, db, 4096, aoff + po);
                        if (memcmp(bb, db, 4096)) {
                            int nd = 0; for (int k = 0; k < 4096; k++) if (((unsigned char*)bb)[k] != ((unsigned char*)db)[k]) nd++;
                            printf("BAD off_mb=%llu pageoff=%llu diffbytes=%d\n", aoff >> 20, po >> 10, nd);
                            printf("  buf:"); for (int k=0;k<24;k++) printf(" %02x", ((unsigned char*)bb)[k]); printf("\n");
                            printf("  dir:"); for (int k=0;k<24;k++) printf(" %02x", ((unsigned char*)db)[k]); printf("\n");
                            printf("  bufhash=%016llx dirhash=%016llx\n",
                                   (unsigned long long)hb, (unsigned long long)hd);
                            break;
                        }
                    }
                    fflush(stdout);
                }
            }
            seg_start = done; hb = 1469598103934665603ULL; hd = 1469598103934665603ULL;
        }
    }
    clock_gettime(CLOCK_MONOTONIC, &t1);
    printf("RESULT total=%d bad=%d bytes=%llu sec=%.2f\n", total, bad, done,
           (t1.tv_sec - t0.tv_sec) + (t1.tv_nsec - t0.tv_nsec) / 1e9);
    return 0;
}
