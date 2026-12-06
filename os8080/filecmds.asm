;=====================================================================
; 8080 OS - filecmds.asm: the file commands (DIR, TYPE, LOAD, SAVE, DEL,
; FORMAT) and RUN. Each one reads the directory from the disk first, so a
; disk changed by a PC tool between commands is always seen as it is.
; On any problem they print a message and return CY.
;=====================================================================

; DIR: list the files and their sizes.
CMD_DIR: CALL   ENDARGS
        RC
        CALL    DIRLD
        RC
        XRA     A
        STA     NFILES
        LXI     H,DIRBUF
        MVI     C,DIRENTS
DIRLP:  CALL    INUSE
        JZ      DIRNXT          ; a free entry
        LDA     NFILES
        INR     A
        STA     NFILES
        PUSH    B
        CALL    PUTNAME         ; "HELLO.TXT    "
        PUSH    H
        LXI     D,14            ; then its length
        DAD     D
        MOV     A,M
        INX     H
        MOV     H,M
        MOV     L,A
        CALL    PUTDEC
        CALL    NEWLINE
        POP     H
        POP     B
DIRNXT: LXI     D,ENTSIZE
        DAD     D
        DCR     C
        JNZ     DIRLP
        LDA     NFILES          ; "3 file(s)"
        MOV     L,A
        MVI     H,0
        CALL    PUTDEC
        LXI     H,FILES_MSG
        JMP     PUTSNL

; TYPE name: show a text file.
CMD_TYPE: CALL  GETNAME
        RC
        CALL    ENDARGS
        RC
                                ; fall into TYPEF

; TYPEF: show the file named in FNAME. Line ends are shown as CR LF, whatever the file
; uses. CY (after a message) if there is no such file, or on a disk error.
TYPEF:  CALL    OPENF           ; FSECT, FLEN = where the file is, how long
        RC
        MVI     A,LF
        STA     LASTCH
TYLOOP: LHLD    FLEN
        MOV     A,H
        ORA     L
        JZ      TYEND           ; all shown
        CALL    RDNEXT          ; the next sector; B = how many of its bytes to show
        RC
        LXI     H,SECBUF
TYBYTE: MOV     A,M
        STA     LASTCH
        CPI     CR
        JZ      TYSKIP          ; CR: skip (the LF that follows starts the new line)
        CPI     LF
        JNZ     TYOUT
        CALL    NEWLINE
        JMP     TYSKIP
TYOUT:  CALL    PUTCHAR
TYSKIP: INX     H
        DCR     B
        JNZ     TYBYTE
        JMP     TYLOOP
TYEND:  LDA     LASTCH          ; finish the last line, if the file did not
        CPI     LF
        RZ
        JMP     NEWLINE

; LOAD name addr: copy a file into memory, starting at addr.
CMD_LOAD: CALL  GETNAME
        RC
        CALL    GETHEX          ; HL = where it goes
        JC      BADNUM
        SHLD    ADDR
        CALL    ENDARGS
        RC
        CALL    OPENF
        RC
        CALL    LOADF
        RC
        LXI     H,LOADED_MSG    ; "Loaded 123 bytes"
        JMP     SAYSIZE

; RUN name [arguments]: load a program at PROGRAM (2100H) and start it there.
; With no type in the name, .COM is used. Typing just the name does the same.
; The program starts with DE pointing to its arguments (the rest of the line,
; ending with a 0), and goes back to the shell with RET.
CMD_RUN: CALL   GETNAME
        RC
        CALL    FINDPROG
        RC
        CALL    LOADPROG
        RC
        CALL    SKIPSP          ; DE -> the arguments
        JMP     PROGRAM         ; the shell's CALL left the return address on the stack

; FINDPROG: find the program named in FNAME. Only .COM files are programs: with no
; type, .COM is added; any other type is refused (so a text file is never run as code).
; CY (after a message, unless QUIET) if it is not there. Keeps DE.
FINDPROG: LXI   H,FNAME+8
        MOV     A,M
        CPI     ' '
        JZ      FPCOM           ; no type: make it COM
        CALL    ISCOM           ; a type: it must be COM
        JNZ     NOTCOM
        JMP     FPOPEN
FPCOM:  MVI     M,'C'
        INX     H
        MVI     M,'O'
        INX     H
        MVI     M,'M'
FPOPEN: PUSH    D
        CALL    OPENF
        POP     D
        RET
NOTCOM: MVI     A,E_NOTCOM
        JMP     FAIL

; ISCOM: Z if the type in FNAME is COM. Changes A, HL.
ISCOM:  LXI     H,FNAME+8
; ISCOMHL: Z if the 3 bytes at HL (a file's type) are COM. Changes A, HL.
ISCOMHL: MOV    A,M
        CPI     'C'
        RNZ
        INX     H
        MOV     A,M
        CPI     'O'
        RNZ
        INX     H
        MOV     A,M
        CPI     'M'
        RET

; LOADPROG: copy the program found by FINDPROG to PROGRAM, if it fits below the
; OS's buffers. CY (after a message) if not, or on a disk error. Keeps DE.
LOADPROG: PUSH  D
        LHLD    FLEN            ; at most PROGMAX bytes
        LXI     D,PROGMAX+1
        CALL    CMPHD
        JNC     TOOBIG
        LXI     H,PROGRAM
        SHLD    ADDR
        CALL    LOADF
        POP     D
        RET
TOOBIG: POP     D
        MVI     A,E_PROGBIG
        JMP     FAIL

; LOADF: copy the file opened by OPENF (FSECT, FLEN) into memory at ADDR.
; CY (after a message) on a disk error. Changes A, B, DE, HL.
LOADF:  LHLD    FLEN
        MOV     A,H
        ORA     L
        RZ                      ; all copied (ORA left NC)
        CALL    RDNEXT          ; the next sector; B = how many of its bytes to copy
        RC
        LXI     D,SECBUF
        LHLD    ADDR
LFCOPY: LDAX    D
        MOV     M,A
        INX     D
        INX     H
        DCR     B
        JNZ     LFCOPY
        SHLD    ADDR
        JMP     LOADF

; SAVE name addr n: save n bytes of memory, starting at addr, as a file.
; A file with the same name is replaced.
CMD_SAVE: CALL  GETNAME
        RC
        CALL    GETHEX          ; the address
        JC      BADNUM
        SHLD    ADDR
        CALL    GETHEX          ; the length
        JC      BADNUM
        SHLD    FLEN
        SHLD    SIZE
        CALL    ENDARGS
        RC
        CALL    SAVEF
        RC
        LXI     H,SAVED_MSG     ; "Saved 123 bytes"
        JMP     SAYSIZE

; DEL name: delete a file.
CMD_DEL: CALL   GETNAME
        RC
        CALL    ENDARGS
        RC
        CALL    DELF
        RC
        LXI     H,DELETED_MSG
        JMP     PUTSNL

; FORMAT: after a Y, write a new header and an empty directory.
CMD_FORMAT: CALL ENDARGS
        RC
        LXI     H,ERASE_MSG     ; "Erase everything on the disk? (Y/N) "
        CALL    PUTS
        CALL    GETCHAR
        CALL    PUTCHAR         ; show the answer
        PUSH    PSW
        CALL    NEWLINE
        POP     PSW
        ANI     0DFH            ; 'y' -> 'Y'
        CPI     'Y'
        RNZ                     ; anything else: leave the disk alone
        CALL    ZEROBUF         ; the header: "8080FS", version, size, then zeros
        LXI     H,MAGIC
        LXI     D,SECBUF
        MVI     C,7
FMHEAD: MOV     A,M
        STAX    D
        INX     H
        INX     D
        DCR     C
        JNZ     FMHEAD
        IN      DSKSZLO         ; the disk says how big it is
        STAX    D
        INX     D
        IN      DSKSZHI
        STAX    D
        LXI     H,0
        LXI     D,SECBUF
        CALL    DISKWR
        JC      DISKERR
        CALL    ZEROBUF         ; an empty directory: sectors 1-4 all zeros
        LXI     H,DIRSEC
FMDIR:  CALL    DISKWR
        JC      DISKERR
        INX     H
        MOV     A,L
        CPI     DIRSEC+DIRSECS
        JNZ     FMDIR
        LXI     H,FORMATTED_MSG
        JMP     PUTSNL

; SAYSIZE: print the text at HL, then SIZE as a decimal number, then " bytes".
SAYSIZE: CALL   PUTS
        LHLD    SIZE
        CALL    PUTDEC
        LXI     H,BYTES_MSG
        JMP     PUTSNL

; Messages
FILES_MSG:  DB  ' file(s)',0
SAVED_MSG:  DB  'Saved ',0
LOADED_MSG: DB  'Loaded ',0
BYTES_MSG:  DB  ' bytes',0
DELETED_MSG: DB 'Deleted',0
ERASE_MSG:  DB  'Erase everything on the disk? (Y/N) ',0
FORMATTED_MSG: DB 'Disk formatted',0
