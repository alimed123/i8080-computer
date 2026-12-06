;=====================================================================
; 8080 OS - filecalls.asm: the file system calls, for programs.
; A file is named by text, as it would be typed: NAME or NAME.EXT, in upper
; or lower case, ending with a 0 (or a space). The calls print nothing: on a
; failure they return CY with an error number in A (E_DISK, ... in defs.asm),
; and the ERRMSG call gives its message.
;=====================================================================

; FLOAD (system call): load the file named by the text at HL into memory at DE, if it
; is at most BC bytes long. NC: HL = its length. CY: A = the error number (E_TOOBIG if
; it is longer: then nothing is loaded). Keeps BC, DE.
FLOAD:  PUSH    B
        PUSH    D
        CALL    SYSNAME         ; FNAME = the name
        JC      FLDEND
        CALL    OPENF           ; FLEN, SIZE = its length
        JC      FLDEND
        POP     D               ; (BC and DE as they were given)
        POP     B
        PUSH    B
        PUSH    D
        LHLD    FLEN            ; does it fit in BC bytes?
        MOV     A,C
        SUB     L
        MOV     A,B
        SBB     H
        JC      FLDBIG          ; BC < its length: no
        XCHG                    ; it goes at DE
        SHLD    ADDR
        CALL    LOADF
        LHLD    SIZE            ; HL = its length (LHLD keeps the flags)
FLDEND: POP     D
        POP     B
        JMP     SYSEND
FLDBIG: MVI     A,E_TOOBIG
        CALL    FAIL
        JMP     FLDEND

; FSAVE (system call): save the BC bytes at DE as a file named by the text at HL. A file
; with that name is replaced. CY: A = the error number. Keeps BC, DE, HL.
FSAVE:  PUSH    H
        PUSH    B
        PUSH    D
        XCHG                    ; the data: from DE...
        SHLD    ADDR
        MOV     H,B             ; ...BC bytes of it
        MOV     L,C
        SHLD    FLEN
        XCHG                    ; HL = the name again
        CALL    SYSNAME
        CNC     SAVEF
        JMP     SYSEND3

; FDEL (system call): delete the file named by the text at HL. CY: A = the error number.
; Keeps BC, DE, HL.
FDEL:   PUSH    H
        PUSH    B
        PUSH    D
        CALL    SYSNAME
        CNC     DELF
        JMP     SYSEND3

; FDIR (system call): the next file in the directory, from entry A (0-63) on. Start with
; A = 0, which also reads the directory from the disk; then give it the A it returned.
; NC: the file's name is at DE, as text (NAME.EXT and a 0: at most 13 bytes), HL = its
; length, and A = the entry to ask for next. CY: A = 0 if there are no more files, or
; else the error number. Keeps BC, DE.
FDIR:   PUSH    B
        PUSH    D
        MOV     C,A             ; C = the entry number
        MVI     A,1
        STA     QUIET
        MOV     A,C
        ORA     A
        JNZ     FDRFROM
        CALL    DIRLD           ; the first call: read the directory
        JC      FDREND
        MVI     C,0
FDRFROM: MOV    L,C             ; HL = its entry: DIRBUF + 16 * C
        MVI     H,0
        DAD     H
        DAD     H
        DAD     H
        DAD     H
        LXI     D,DIRBUF
        DAD     D
FDRLOOP: MOV    A,C
        CPI     DIRENTS
        JNC     FDRNONE         ; past the last entry
        CALL    INUSE
        JNZ     FDRFIND
        LXI     D,ENTSIZE       ; a free entry: try the next
        DAD     D
        INR     C
        JMP     FDRLOOP
FDRNONE: XRA    A               ; no more files: CY, and A = 0
        STA     ERRNUM
        STC
        JMP     FDREND
FDRFIND: POP    D               ; DE = where its name goes
        PUSH    D
        PUSH    B
        CALL    NAMETEXT
        POP     B
        LXI     D,14            ; HL = its length
        DAD     D
        MOV     A,M
        INX     H
        MOV     H,M
        MOV     L,A
        MOV     A,C             ; A = the entry after this one
        INR     A
        ORA     A               ; NC
FDREND: POP     D
        POP     B
        JMP     SYSEND

; SYSNAME: the start of the file calls that take a name: no messages from here on,
; and FNAME = the name in the text at HL. CY (A = E_NAME) if it is not a good name.
; Keeps DE. Changes A, BC, HL.
SYSNAME: MVI    A,1
        STA     QUIET
        PUSH    D
        XCHG
        CALL    GETNAME
        POP     D
        RET

; SYSEND3: the end of a file call that keeps BC, DE and HL (pushed in that order: HL
; first). SYSEND: the end of every file call: messages on again, and on a failure,
; A = the error number. Both keep the flags.
SYSEND3: POP    D
        POP     B
        POP     H
SYSEND: PUSH    PSW
        XRA     A
        STA     QUIET
        POP     PSW
        RNC
        LDA     ERRNUM
        RET
