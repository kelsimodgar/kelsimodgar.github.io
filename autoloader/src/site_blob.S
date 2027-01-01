/* The packed jailbreak page (build/site_blob.bin, made by scripts/pack_web.py)
   is linked into read-only data. Compile with -I build so .incbin finds the
   file. The _WIN32 branch is for the host smoke test only. */
#ifdef _WIN32
    .section .rdata,"dr"
#else
    .section .rodata
#endif
    .global site_blob
    .balign 16
site_blob:
    .incbin "site_blob.bin"
    .global site_blob_end
site_blob_end:
#ifndef _WIN32
    .section .note.GNU-stack,"",@progbits
#endif
