;=====================================================================
; 8080 OS - errors.asm: the errors the OS can report. Each has a number
; (E_DISK, ... in defs.asm), for programs, and a message, for people.
;=====================================================================

; FAIL: error number A has happened. Print its message on a line of its own (unless
; QUIET is set), remember it in ERRNUM, and return CY with A = the number. Changes HL.
FAIL:   STA     ERRNUM
        LDA     QUIET           ; (no message while the shell is only looking around,
        ORA     A               ; or in a program's file call)
        JNZ     FAILED
        LDA     ERRNUM
        CALL    ERRMSG          ; HL = its message
        CALL    PUTSNL
FAILED: LDA     ERRNUM
        STC
        RET

; ERRMSG: HL = the message for error number A (a number it does not know gets a
; general one). Keeps the other registers.
ERRMSG: PUSH    PSW
        PUSH    D
        DCR     A               ; the numbers start at 1
        CPI     E_LAST
        JC      EMKNOWN
        MVI     A,E_LAST        ; not a number we know: the entry after the last
EMKNOWN: ADD    A               ; 2 bytes per entry
        MOV     E,A
        MVI     D,0
        LXI     H,ERRTAB
        DAD     D
        MOV     E,M
        INX     H
        MOV     D,M
        XCHG
        POP     D
        POP     PSW
        RET

; The messages, in the order of the numbers.
ERRTAB: DW      DISK_MSG        ; E_DISK
        DW      NOTFS_MSG       ; E_NOTFS
        DW      NOFILE_MSG      ; E_NOFILE
        DW      NAME_MSG        ; E_NAME
        DW      FULL_MSG        ; E_FULL
        DW      DIRFULL_MSG     ; E_DIRFULL
        DW      TOOBIG_MSG      ; E_TOOBIG
        DW      NOTCOM_MSG      ; E_NOTCOM
        DW      PROGBIG_MSG     ; E_PROGBIG
        DW      ERROR_MSG       ; any other number

; Messages
DISK_MSG:   DB  'Disk error (is there a disk?)',0
NOTFS_MSG:  DB  'The disk is not formatted (use FORMAT)',0
NOFILE_MSG: DB  'No such file',0
NAME_MSG:   DB  'Bad file name (use NAME or NAME.EXT)',0
FULL_MSG:   DB  'The disk is full',0
DIRFULL_MSG: DB 'The directory is full (64 files)',0
TOOBIG_MSG: DB  'The file does not fit in the memory given for it',0
NOTCOM_MSG: DB  'Only .COM files can be run',0
PROGBIG_MSG: DB 'Program too big (it must fit in 2100-DFFF)',0
ERROR_MSG:  DB  'Error',0
