#define _GNU_SOURCE
#include <stdio.h>
#include <stdlib.h>
#include <stdint.h>
#include <string.h>
#include <unistd.h>
#include <fcntl.h>
#include <errno.h>
#include <sys/mman.h>
#include <time.h>

static size_t PAGE = 4096;

static uint64_t make_pat(size_t idx, int salt) {
    uint64_t x = 0x9E3779B97F4A7C15ULL * (uint64_t)(idx + 1) ^ (0xDEADBEEFCAFEBABEULL + (uint64_t)salt);
    x ^= x >> 33; x *= 0xff51afd7ed558ccdULL; x ^= x >> 33;
    return x;
}

static uint64_t get_pfn(int pm, void *addr) {
    uint64_t ent = 0;
    off_t off = ((uintptr_t)addr / PAGE) * 8;
    if (pread(pm, &ent, 8, off) != 8) return 0;
    if (!(ent & (1ULL << 63))) return 0;
    return ent & ((1ULL << 55) - 1);
}

static int cmp64(const void *a, const void *b) {
    uint64_t x = *(const uint64_t *)a, y = *(const uint64_t *)b;
    return x < y ? -1 : (x > y);
}

int main(int argc, char **argv) {
    size_t mb = argc > 1 ? (size_t)atoll(argv[1]) : 3400;
    size_t bytes = mb << 20;
    size_t npages = bytes / PAGE;
    fprintf(stderr, "memtest2: %zu MB (%zu pages)\n", mb, npages);

    int pm = open("/proc/self/pagemap", O_RDONLY);
    void *p = mmap(NULL, bytes, PROT_READ | PROT_WRITE,
                   MAP_PRIVATE | MAP_ANONYMOUS | MAP_NORESERVE, -1, 0);
    if (p == MAP_FAILED) { perror("mmap"); return 2; }
    fprintf(stderr, "mapped at %p\n", p);

    struct timespec t0, t1;
    clock_gettime(CLOCK_MONOTONIC, &t0);
    for (size_t i = 0; i < npages; i++) {
        volatile uint64_t *q = (volatile uint64_t *)((char *)p + i * PAGE);
        uint64_t pat = make_pat(i, 1);
        for (size_t j = 0; j < PAGE / 8; j++) q[j] = pat ^ (j * 0x1000193ULL);
        if ((i & 0xFFFF) == 0 && i) fprintf(stderr, "write %zu MB\n", (i * PAGE) >> 20);
    }
    clock_gettime(CLOCK_MONOTONIC, &t1);
    fprintf(stderr, "write done %.2fs\n", (t1.tv_sec - t0.tv_sec) + (t1.tv_nsec - t0.tv_nsec) / 1e9);

    // PASS 1: verify all pages, aggregate by physical 64MB bucket
    size_t errpages = 0, errwords = 0;
    size_t first_i = (size_t)-1, last_i = 0;
    uint64_t first_pfn = 0, last_pfn = 0, minbad = ~0ULL, maxbad = 0;
    size_t bucket[256]; memset(bucket, 0, sizeof(bucket)); // pfn >> 14 = 64MB
    clock_gettime(CLOCK_MONOTONIC, &t0);
    for (size_t i = 0; i < npages; i++) {
        volatile uint64_t *q = (volatile uint64_t *)((char *)p + i * PAGE);
        uint64_t pat = make_pat(i, 1);
        size_t bad = 0; uint64_t got0 = 0, exp0 = 0;
        for (size_t j = 0; j < PAGE / 8; j++) {
            uint64_t exp = pat ^ (j * 0x1000193ULL);
            uint64_t got = q[j];
            if (got != exp) { if (!bad) { got0 = got; exp0 = exp; } bad++; }
        }
        if (bad) {
            uint64_t pfn = get_pfn(pm, (void *)q);
            errpages++; errwords += bad;
            if (first_i == (size_t)-1) { first_i = i; first_pfn = pfn; }
            last_i = i; last_pfn = pfn;
            if (pfn < minbad) minbad = pfn;
            if (pfn > maxbad) maxbad = pfn;
            bucket[pfn >> 14]++;
            if (errpages <= 3) {
                fprintf(stderr, "SAMPLE i=%zu vaddr=%p pfn=0x%llx bad=%zu exp=%016llx got=%016llx\n",
                        i, (void *)q, (unsigned long long)pfn, bad,
                        (unsigned long long)exp0, (unsigned long long)got0);
                // try rewrite this page, then re-read
                for (size_t j = 0; j < PAGE / 8; j++) q[j] = make_pat(i, 1) ^ (j * 0x1000193ULL);
                __sync_synchronize();
                size_t bad2 = 0; uint64_t got2 = 0;
                for (size_t j = 0; j < PAGE / 8; j++) {
                    uint64_t exp = make_pat(i, 1) ^ (j * 0x1000193ULL);
                    if (q[j] != exp) { if (!bad2) got2 = q[j]; bad2++; }
                }
                fprintf(stderr, "  REWRITE i=%zu bad_after=%zu got=%016llx\n", i, bad2, (unsigned long long)got2);
                // rewrite again and read back twice to see if write ever sticks
                for (size_t j = 0; j < PAGE / 8; j++) q[j] = 0x1122334455667788ULL;
                __sync_synchronize();
                fprintf(stderr, "  REWRITE2 q[0]=%016llx q[1]=%016llx pfn2=0x%llx\n",
                        (unsigned long long)q[0], (unsigned long long)q[1],
                        (unsigned long long)get_pfn(pm, (void *)q));
            }
        }
        if ((i & 0x3FFFF) == 0 && i) fprintf(stderr, "verify %zu MB errpages=%zu\n", (i * PAGE) >> 20, errpages);
    }
    clock_gettime(CLOCK_MONOTONIC, &t1);
    fprintf(stderr, "VERIFY done %.2fs errpages=%zu errwords=%zu first_i=%zu last_i=%zu\n",
            (t1.tv_sec - t0.tv_sec) + (t1.tv_nsec - t0.tv_nsec) / 1e9,
            errpages, errwords, first_i, last_i);
    if (errpages)
        fprintf(stderr, "BADPFN min=0x%llx max=0x%llx first=0x%llx last=0x%llx\n",
                (unsigned long long)minbad, (unsigned long long)maxbad,
                (unsigned long long)first_pfn, (unsigned long long)last_pfn);
    for (int b = 0; b < 256; b++)
        if (bucket[b]) fprintf(stderr, "BUCKET phys 0x%llx MB errpages=%zu\n", (unsigned long long)b << 6, bucket[b]);

    // duplicate PFN check
    if (pm >= 0) {
        uint64_t *pfns = malloc(npages * 8);
        if (pfns) {
            for (size_t i = 0; i < npages; i++) pfns[i] = get_pfn(pm, (char *)p + i * PAGE);
            uint64_t pmin = ~0ULL, pmax = 0;
            for (size_t i = 0; i < npages; i++) { if (pfns[i]) { if (pfns[i] < pmin) pmin = pfns[i]; if (pfns[i] > pmax) pmax = pfns[i]; } }
            qsort(pfns, npages, 8, cmp64);
            size_t dup = 0;
            for (size_t i = 1; i < npages; i++) if (pfns[i] && pfns[i] == pfns[i-1]) dup++;
            fprintf(stderr, "PFNSTAT dups=%zu min=0x%llx max=0x%llx\n", dup,
                    (unsigned long long)pmin, (unsigned long long)pmax);
            free(pfns);
        }
    }
    fprintf(stderr, "memtest2 done\n");
    return 0;
}
