; HI - a small program that lives on the disk.
; Run it from the shell by typing   HI   (or RUN HI).
; It prints through the OS's system calls, at fixed addresses in the ROM.

SYS_PUTS EQU    0043H           ; print the text at HL, up to a 0 byte

        ORG     2100H           ; RUN loads programs here
        LXI     H,TEXT
        CALL    SYS_PUTS
        RET                     ; back to the shell

TEXT:   DB      'Hi! I was loaded from the disk.',0
