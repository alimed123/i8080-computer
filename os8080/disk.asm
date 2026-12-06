;=====================================================================
; 8080 OS - disk.asm: the disk driver. The disk (cpu8080/disk.py) has
; 256-byte sectors, read and written through I/O ports 10H-15H.
;=====================================================================

; DISKRD: read sector HL into the 256 bytes at DE. CY on a disk error. Keeps DE, HL.
; Changes A, B.
DISKRD: MOV     A,L             ; select the sector
        OUT     DSKLO
        MOV     A,H
        OUT     DSKHI
        MVI     A,DREAD
        OUT     DSKCMD
        CALL    DWAIT
        RC
        PUSH    D
        MVI     B,0             ; 256 bytes
DRLOOP: IN      DSKDATA
        STAX    D
        INX     D
        DCR     B
        JNZ     DRLOOP
        POP     D
        RET                     ; (still NC from DWAIT)

; DISKWR: write the 256 bytes at DE to sector HL. CY on a disk error. Keeps DE, HL.
; Changes A, B.
DISKWR: MOV     A,L             ; select the sector (this also starts the buffer at 0)
        OUT     DSKLO
        MOV     A,H
        OUT     DSKHI
        PUSH    D
        MVI     B,0             ; 256 bytes into the disk's buffer
DWLOOP: LDAX    D
        OUT     DSKDATA
        INX     D
        DCR     B
        JNZ     DWLOOP
        POP     D
        MVI     A,DWRITE
        OUT     DSKCMD
                                ; fall into DWAIT

; DWAIT: wait while the disk is busy. CY if the last command failed, or if there is
; no disk at all (nothing on the bus reads as FFH). Changes A.
DWAIT:  IN      DSKCMD
        CPI     0FFH
        STC
        RZ                      ; FFH: no disk
        ORA     A               ; bit 7 (busy) -> the sign flag
        JM      DWAIT
        RAR                     ; bit 0 (error) -> CY
        RET
