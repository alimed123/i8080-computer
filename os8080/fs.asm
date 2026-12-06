;=====================================================================
; 8080 OS - fs.asm: the file system ("8080FS"). It is described in
; fs8080/filesystem.py, which is a Python version of the same thing.
; The two must make the same choices.
;=====================================================================

; DIRLD: read the header (checking it is an 8080FS disk) and the directory.
; CY (after a message) if there is no disk or it is not formatted. Changes A, B, DE, HL.
DIRLD:  LXI     H,0             ; the header, into SECBUF
        LXI     D,SECBUF
        CALL    DISKRD
        JC      DISKERR
        LXI     H,MAGIC         ; "8080FS" and version 1?
        MVI     B,7
DLCHK:  LDAX    D
        CMP     M
        JNZ     NOTFS
        INX     D
        INX     H
        DCR     B
        JNZ     DLCHK
        XCHG                    ; then the disk's size
        MOV     E,M
        INX     H
        MOV     D,M
        XCHG
        SHLD    FSSIZE
        LXI     H,DIRSEC        ; the directory, into DIRBUF
        LXI     D,DIRBUF
DLDIR:  CALL    DISKRD
        JC      DISKERR
        INR     D               ; the next 256 bytes of DIRBUF
        INX     H
        MOV     A,L
        CPI     DIRSEC+DIRSECS
        JNZ     DLDIR
        RET                     ; (CPI found them equal: NC)

; DIRSV: write the directory back to the disk. CY (after a message) on a disk error.
DIRSV:  LXI     H,DIRSEC
        LXI     D,DIRBUF
DSDIR:  CALL    DISKWR
        JC      DISKERR
        INR     D
        INX     H
        MOV     A,L
        CPI     DIRSEC+DIRSECS
        JNZ     DSDIR
        RET

; OPENF: find the file named in FNAME. FSECT = its first sector, FLEN and SIZE = its
; length. CY (after a message) if there is no disk, or no such file.
OPENF:  CALL    DIRLD
        RC
        CALL    FINDF
        JC      NOFILE
        LXI     D,12            ; the first sector
        DAD     D
        MOV     E,M
        INX     H
        MOV     D,M
        INX     H
        XCHG
        SHLD    FSECT
        XCHG
        MOV     E,M             ; the length
        INX     H
        MOV     D,M
        XCHG
        SHLD    FLEN
        SHLD    SIZE
        ORA     A               ; NC: found
        RET

; FINDF: find the file named in FNAME in the directory.
; Found: NC, HL = its entry. Not found: CY. Changes A, BC, DE.
FINDF:  LXI     H,DIRBUF
        MVI     C,DIRENTS
FFLOOP: CALL    INUSE
        JZ      FFNEXT          ; a free entry
        PUSH    H
        LXI     D,FNAME         ; compare the 11 bytes of name and type
        MVI     B,11
FFCMP:  LDAX    D
        CMP     M
        JNZ     FFDIFF
        INX     D
        INX     H
        DCR     B
        JNZ     FFCMP
        POP     H               ; the same: found (CMP left NC)
        RET
FFDIFF: POP     H
FFNEXT: LXI     D,ENTSIZE
        DAD     D
        DCR     C
        JNZ     FFLOOP
        STC
        RET

; INUSE: NZ if the directory entry at HL is in use (and NC). Keeps HL. Changes A, DE.
INUSE:  PUSH    H
        LXI     D,11            ; the flags
        DAD     D
        MOV     A,M
        POP     H
        ANI     INUSE_F
        RET

; FREESLOT: HL = the first free directory entry. CY if there is none. Changes A, C, DE.
FREESLOT: LXI   H,DIRBUF
        MVI     C,DIRENTS
FSLOOP: CALL    INUSE
        RZ                      ; free (and NC)
        LXI     D,ENTSIZE
        DAD     D
        DCR     C
        JNZ     FSLOOP
        STC
        RET

; CLRENT: clear the directory entry at HL (16 zeros): the file is gone. Keeps HL. Changes C.
CLRENT: PUSH    H
        MVI     C,ENTSIZE
CLLOOP: MVI     M,0
        INX     H
        DCR     C
        JNZ     CLLOOP
        POP     H
        RET

; SECTS: DE = how many sectors a file of HL bytes needs. Changes A.
SECTS:  MOV     E,H             ; the whole sectors...
        MVI     D,0
        MOV     A,L
        ORA     A
        RZ
        INX     D               ; ...and one more for what is left over
        RET

; SPAN: for the file in the directory entry at HL: ESTART = its first sector, EEND =
; the sector after its last one. Z if it uses no sectors. Keeps HL. Changes A, DE.
SPAN:   PUSH    H
        LXI     D,12
        DAD     D
        MOV     E,M             ; DE = first sector
        INX     H
        MOV     D,M
        INX     H
        XCHG
        SHLD    ESTART
        XCHG
        MOV     A,M             ; HL = length
        INX     H
        MOV     H,M
        MOV     L,A
        CALL    SECTS           ; DE = sectors
        LHLD    ESTART
        DAD     D
        SHLD    EEND
        MOV     A,D
        ORA     E               ; Z if none
        POP     H
        RET

; ALLOC: find the first run of NSECT free sectors ("first fit", as in fs8080):
; start at the first data sector; whenever the run overlaps a file, move to just
; after that file and check every file again.
; Found: NC, HL = its first sector. The disk is full: CY. Changes A, BC, DE.
ALLOC:  LXI     H,DATASEC
        SHLD    CAND
ALSCAN: LXI     H,DIRBUF
        MVI     C,DIRENTS
ALLOOP: CALL    INUSE
        JZ      ALNEXT
        CALL    SPAN            ; ESTART, EEND of this file
        JZ      ALNEXT          ; it has no sectors
        PUSH    H
        LHLD    CAND            ; overlap if CAND < EEND...
        XCHG
        LHLD    EEND
        XCHG
        CALL    CMPHD
        JNC     ALNOV
        LHLD    CAND            ; ...and ESTART < CAND + NSECT
        XCHG
        LHLD    NSECT
        DAD     D
        XCHG
        LHLD    ESTART
        CALL    CMPHD
        JNC     ALNOV
        POP     H               ; they overlap: try just after this file
        LHLD    EEND
        SHLD    CAND
        JMP     ALSCAN          ; and check every file again
ALNOV:  POP     H
ALNEXT: LXI     D,ENTSIZE
        DAD     D
        DCR     C
        JNZ     ALLOOP
        LHLD    CAND            ; no overlaps: does CAND + NSECT fit on the disk?
        XCHG
        LHLD    NSECT
        DAD     D
        XCHG
        LHLD    FSSIZE
        CALL    CMPHD           ; CY if FSSIZE < CAND + NSECT: it does not
        RC
        LHLD    CAND
        RET

; CMPHD: compare HL with DE (unsigned). CY if HL < DE. Changes A.
CMPHD:  MOV     A,L
        SUB     E
        MOV     A,H
        SBB     D
        RET

; CHUNK: how much of the file goes in the next sector: B bytes (0 means 256).
; Takes that much off FLEN. Changes A, HL.
CHUNK:  LHLD    FLEN
        MOV     A,H
        ORA     A
        JZ      CHLAST          ; less than 256 bytes left
        DCR     H               ; a whole sector
        SHLD    FLEN
        MVI     B,0
        RET
CHLAST: MOV     B,L             ; the rest
        LXI     H,0
        SHLD    FLEN
        RET

; RDNEXT: read sector FSECT into SECBUF, move FSECT on, and set B as CHUNK does.
; CY (after a message) on a disk error. Changes A, B, DE, HL.
RDNEXT: LHLD    FSECT
        LXI     D,SECBUF
        CALL    DISKRD
        JC      DISKERR
        INX     H
        SHLD    FSECT
        JMP     CHUNK           ; (CHUNK keeps NC)

; WRNEXT: put the next part of the file (from memory at ADDR) in SECBUF, zeros after
; the end, and write it to sector FSECT. Moves ADDR and FSECT on.
; CY (after a message) on a disk error. Changes A, B, DE, HL.
WRNEXT: CALL    CHUNK           ; B = bytes for this sector
        CALL    ZEROBUF
        LHLD    ADDR
        LXI     D,SECBUF
WNCOPY: MOV     A,M
        STAX    D
        INX     H
        INX     D
        DCR     B
        JNZ     WNCOPY
        SHLD    ADDR
        LHLD    FSECT
        LXI     D,SECBUF
        CALL    DISKWR
        JC      DISKERR
        INX     H
        SHLD    FSECT
        RET

; ZEROBUF: fill SECBUF with zeros. Changes A, HL.
ZEROBUF: LXI    H,SECBUF
        XRA     A
ZBLOOP: MOV     M,A
        INR     L               ; SECBUF starts at xx00H, so L runs 00H-FFH
        JNZ     ZBLOOP
        RET

; GETNAME: read a file name (NAME or NAME.EXT) at DE into FNAME, the way the
; directory stores it: name padded to 8 with spaces, type padded to 3.
; CY (after a message) if there is no valid name. Changes A, BC, HL.
GETNAME: CALL   SKIPSP
        LXI     H,FNAME         ; start with 11 spaces
        MVI     B,11
GNFILL: MVI     M,' '
        INX     H
        DCR     B
        JNZ     GNFILL
        LXI     H,FNAME         ; the name: 1 to 8 characters
        MVI     B,8
        CALL    GNPART
        JC      BADNAME
        MOV     A,B
        CPI     8
        JZ      BADNAME         ; no name at all
        LDAX    D
        CPI     '.'
        JNZ     GNEND
        INX     D               ; the type: 1 to 3 characters
        LXI     H,FNAME+8
        MVI     B,3
        CALL    GNPART
        JC      BADNAME
        MOV     A,B
        CPI     3
        JZ      BADNAME         ; a dot with nothing after it
GNEND:  LDAX    D               ; the name must end here
        ORA     A
        RZ
        CPI     ' '
        RZ
BADNAME: MVI    A,E_NAME
        JMP     FAIL

; GNPART: copy name characters from DE to HL, at most B of them, in upper case; stop
; at anything else. CY if there are more than B. Changes A, B, C.
GNPART: LDAX    D
        CALL    UPCASE
        CALL    ISNAME
        JC      GNPEND          ; not a name character: this part has ended
        MOV     C,A
        MOV     A,B
        ORA     A
        STC
        RZ                      ; one too many
        MOV     M,C
        INX     H
        INX     D
        DCR     B
        JMP     GNPART
GNPEND: ORA     A               ; NC
        RET

; ISNAME: NC if A can be part of a file name: A-Z, 0-9, '-' or '_'. Keeps A.
ISNAME: CPI     '-'
        RZ
        CPI     '_'
        RZ
        CPI     '0'
        RC
        CPI     '9'+1
        CMC
        RNC                     ; 0-9
        CPI     'A'
        RC
        CPI     'Z'+1
        CMC
        RET                     ; A-Z: NC, anything above: CY

; NAMETEXT: write the name in the directory entry at HL as text at DE: NAME.EXT (just
; NAME if it has no type) and a 0, at most 13 bytes. DE ends at the 0. Keeps HL.
; Changes A, C.
NAMETEXT: PUSH  H
        MVI     C,8
NTNAME: MOV     A,M
        CPI     ' '
        JZ      NTNSKIP
        STAX    D
        INX     D
NTNSKIP: INX    H
        DCR     C
        JNZ     NTNAME
        MOV     A,M             ; is there a type?
        CPI     ' '
        JZ      NTEND
        MVI     A,'.'
        STAX    D
        INX     D
        MVI     C,3
NTTYPE: MOV     A,M
        CPI     ' '
        JZ      NTTSKIP
        STAX    D
        INX     D
NTTSKIP: INX    H
        DCR     C
        JNZ     NTTYPE
NTEND:  XRA     A
        STAX    D
        POP     H
        RET

; PUTNAME: print the name in the directory entry at HL as NAME.EXT, then spaces up
; to 13 characters. Keeps HL, DE. Changes A, B, C.
PUTNAME: PUSH   D
        PUSH    H
        LXI     D,NAMEBUF
        CALL    NAMETEXT        ; (DE ends at the 0)
        LXI     H,NAMEBUF
        CALL    PUTS
        MOV     A,L             ; B = 13 - its length (at least 1: it is at most 12)
        ADI     13
        SUB     E
        MOV     B,A
PNPAD:  MVI     A,' '
        CALL    PUTCHAR
        DCR     B
        JNZ     PNPAD
        POP     H
        POP     D
        RET

; SAVEF: save FLEN bytes of memory, from ADDR, as the file named in FNAME. A file
; with the same name is replaced. SIZE is kept for the caller.
; CY (after a message) if there is no room, or on a disk error.
SAVEF:  CALL    DIRLD
        RC
        CALL    FINDF           ; already there? Free its entry (and so its sectors)
        CNC     CLRENT
        LHLD    FLEN            ; how many sectors it needs...
        CALL    SECTS
        XCHG
        SHLD    NSECT
        CALL    ALLOC           ; ...and where they go
        JC      DISKFULL
        SHLD    FSECT
        CALL    FREESLOT        ; HL = its directory entry
        JC      DIRFULL
        LXI     D,FNAME         ; fill in the entry: name and type...
        MVI     C,11
SFNAME: LDAX    D
        MOV     M,A
        INX     D
        INX     H
        DCR     C
        JNZ     SFNAME
        MVI     M,INUSE_F       ; ...flags...
        INX     H
        LDA     FSECT           ; ...first sector...
        MOV     M,A
        INX     H
        LDA     FSECT+1
        MOV     M,A
        INX     H
        LDA     FLEN            ; ...and length
        MOV     M,A
        INX     H
        LDA     FLEN+1
        MOV     M,A
SFLOOP: LHLD    FLEN            ; write the data, a sector at a time
        MOV     A,H
        ORA     L
        JZ      DIRSV           ; and only then the directory
        CALL    WRNEXT
        RC
        JMP     SFLOOP

; DELF: delete the file named in FNAME.
; CY (after a message) if there is no such file, or on a disk error.
DELF:   CALL    DIRLD
        RC
        CALL    FINDF
        JC      NOFILE
        CALL    CLRENT
        JMP     DIRSV

; Failures: print the message on a line of its own and return CY (see FAIL).
DISKERR: MVI    A,E_DISK
        JMP     FAIL
NOTFS:  MVI     A,E_NOTFS
        JMP     FAIL
NOFILE: MVI     A,E_NOFILE
        JMP     FAIL
DISKFULL: MVI   A,E_FULL
        JMP     FAIL
DIRFULL: MVI    A,E_DIRFULL
        JMP     FAIL

; Messages
MAGIC:      DB  '8080FS',1      ; the start of an 8080FS disk header, with the version
