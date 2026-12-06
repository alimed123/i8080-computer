;=====================================================================
; 8080 OS - fm.asm: FILES, the files on the screen as icons, to open with
; the mouse or the keyboard. A program (.COM) runs; any other file opens in
; EDIT (or, if EDIT.COM is not on the disk, is shown as TYPE shows it).
;=====================================================================

; FILES: the icons. Click one to open it, or choose one with the arrow keys and press
; Enter. [ Exit ] (or Esc) goes back to the shell.
CMD_FILES: CALL ENDARGS
        RC
        XRA     A               ; the first file is the chosen one
        STA     FMSEL
FMSTART: CALL   DIRLD           ; (a message, and back to the shell, if there is no disk)
        RC
        DI                      ; forget clicks made before FILES (but not those made
        XRA     A               ; while the icons are being drawn: they wait in CLICKED)
        STA     CLICKED
        EI
        CALL    FMDRAW
FMWAIT: CALL    KEYHIT
        JZ      FMMOUSE
        CALL    GETCHAR
        CPI     ESC
        JZ      FMEXIT          ; Esc: back to the shell
        CPI     CR
        JZ      FMENTER
        CALL    FMMOVE          ; the arrow keys choose another file
        JMP     FMWAIT
FMMOUSE: CALL   CLICK           ; H = row, L = column
        JNZ     FMCLICK
        HLT                     ; nothing yet: sleep until the next interrupt
        JMP     FMWAIT
FMCLICK: MOV    A,H
        ORA     A
        JNZ     FMICONS
        MOV     A,L             ; the title bar: the [ Exit ] button?
        CPI     FMEXITX
        JNC     FMEXIT
        JMP     FMWAIT
FMICONS: CALL   FMHIT           ; which icon was clicked? A = its number
        JC      FMWAIT          ; (none)
        JMP     FMOPEN
FMENTER: LDA    FMCOUNT         ; Enter: the chosen one (if there are any files)
        ORA     A
        JZ      FMWAIT
        LDA     FMSEL

; Open file number A: run it, or edit (or show) it.
FMOPEN: STA     FMSEL           ; (it is the chosen one from now on)
        CALL    FMENTRY         ; HL = its directory entry
        LXI     D,FNAME         ; FNAME = its name
        MVI     C,11
FMNAME: MOV     A,M
        STAX    D
        INX     H
        INX     D
        DCR     C
        JNZ     FMNAME
        CALL    CLS
        CALL    ISCOM
        JNZ     FMDOC
        CALL    FINDPROG        ; a program: run it, with no arguments
        JC      FMBACK
        CALL    LOADPROG
        JC      FMBACK
        LXI     D,NOARGS
        CALL    PROGRAM
        JMP     FMDONE
FMDOC:  LXI     H,FNAME         ; another file: its name as text, for EDIT
        LXI     D,NAMEBUF
        CALL    NAMETEXT
        LXI     H,EDIT_NAME     ; is EDIT.COM on the disk? (no message if it is not)
        LXI     D,FNAME
        MVI     C,11
FMEDIT: MOV     A,M
        STAX    D
        INX     H
        INX     D
        DCR     C
        JNZ     FMEDIT
        MVI     A,1
        STA     QUIET
        CALL    FINDPROG
        PUSH    PSW
        XRA     A
        STA     QUIET
        POP     PSW
        JC      FMTYPE
        CALL    LOADPROG
        JC      FMBACK
        LXI     D,NAMEBUF       ; run EDIT, with the file's name as its argument
        CALL    PROGRAM
FMDONE: LDA     CURX            ; did the program leave the screen empty (as EDIT does)?
        MOV     B,A             ; (then the cursor is at the top left)
        LDA     CURY
        ORA     B
        JZ      FMSTART         ; yes: straight back to the icons
        JMP     FMBACK          ; no: wait, so what it shows can be read
FMTYPE: LXI     D,NAMEBUF       ; no EDIT: just show the file
        CALL    GETNAME
        CALL    TYPEF
FMBACK: CALL    FRESHLINE
        LXI     H,FMBACK_MSG    ; "Press a key or click to go back"
        CALL    PUTS
        CALL    WAITANY
        JMP     FMSTART
FMEXIT: JMP     CLS             ; an empty screen, and back to the shell

; FMMOVE: an arrow key in A chooses the file to the left or right, or above or below,
; if there is one there. Other keys do nothing. Changes A, BC, DE, HL.
FMMOVE: MOV     B,A
        LDA     FMSEL
        MOV     H,A             ; H = the chosen one now
        MOV     A,B
        CPI     K_LEFT
        JZ      FMLEFT
        CPI     K_RIGHT
        JZ      FMRIGHT
        CPI     K_UP
        JZ      FMUP
        CPI     K_DOWN
        RNZ
        MOV     A,H             ; down: a row on
        ADI     FMCOLS
        JMP     FMTRY
FMUP:   MOV     A,H             ; up: a row back
        SUI     FMCOLS
        RC                      ; (on the top row already)
        JMP     FMSET
FMLEFT: MOV     A,H
        ORA     A
        RZ
        DCR     A
        JMP     FMSET
FMRIGHT: MOV    A,H
        INR     A
FMTRY:  LXI     H,FMCOUNT       ; is there a file there?
        CMP     M
        RNC
FMSET:  STA     FMSEL
        JMP     FMNAMES         ; show the new choice

; FMDRAW: draw the FILES screen from the directory in DIRBUF, and fill FMLIST.
FMDRAW: CALL    CLS
        XRA     A               ; the title bar: row 0, in inverse video
        CALL    INVROW
        LXI     H,0001H         ; (row 0, column 1)
        CALL    GOTOXY
        LXI     H,FMTITLE_MSG
        CALL    PUTSINV
        LXI     H,FMEXITX       ; (row 0, column FMEXITX)
        CALL    GOTOXY
        LXI     H,FMEXIT_MSG
        CALL    PUTSINV
        XRA     A
        STA     FMCOUNT
        LXI     H,DIRBUF
        MVI     C,DIRENTS
FDLOOP: CALL    INUSE
        JZ      FDNEXT          ; a free entry
        LDA     FMCOUNT
        CPI     FMMAX
        JNC     FDNEXT          ; no more room on the screen
        PUSH    B
        PUSH    H
        MOV     B,H             ; FMLIST[FMCOUNT] = this entry
        MOV     C,L
        ADD     A
        MOV     E,A
        MVI     D,0
        LXI     H,FMLIST
        DAD     D
        MOV     M,C
        INX     H
        MOV     M,B
        POP     H
        PUSH    H
        LDA     FMCOUNT         ; its picture
        CALL    FMICON
        LDA     FMCOUNT
        INR     A
        STA     FMCOUNT
        POP     H
        POP     B
FDNEXT: LXI     D,ENTSIZE
        DAD     D
        DCR     C
        JNZ     FDLOOP
        LDA     FMSEL           ; the chosen one must be one of them (files may have
        LXI     H,FMCOUNT       ; gone since it was chosen)
        CMP     M
        JC      FDNAMES
        XRA     A
        STA     FMSEL
FDNAMES: CALL   FMNAMES
        MVI     A,ROWS-1        ; the help bar: the bottom row, in inverse video
        CALL    INVROW
        LXI     H,(ROWS-1)*256+1  ; (row 24, column 1)
        CALL    GOTOXY
        LXI     H,FMHELP_MSG
        JMP     PUTSINV

; FMICON: draw the picture of icon number A, for the file in the directory entry at HL:
; a program (.COM) or a document. Changes A, BC, DE, HL.
FMICON: PUSH    H
        CALL    FMCELL          ; H = its top row, L = its first column
        INR     L               ; the picture is 8 wide, in the middle of the 13
        INR     L
        XCHG                    ; D = row, E = column
        POP     H
        PUSH    D
        LXI     D,8             ; its type
        DAD     D
        CALL    ISCOMHL
        LXI     H,DOC_ICON
        JNZ     FIDRAW
        LXI     H,PROG_ICON
FIDRAW: POP     D
        MVI     C,3             ; 3 rows of 8
FIROW:  PUSH    B
        PUSH    D
        PUSH    H
        XCHG
        CALL    VADDR           ; where the row goes in video memory...
        XCHG
        POP     H
        MVI     B,8
FICOPY: MOV     A,M             ; ...and there it goes
        STAX    D
        INX     H
        INX     D
        DCR     B
        JNZ     FICOPY
        POP     D
        POP     B
        INR     D               ; the next row
        DCR     C
        JNZ     FIROW
        RET

; FMNAMES: write the files' names under their pictures, the chosen one (FMSEL) in
; inverse video. Changes A, BC, DE, HL.
FMNAMES: MVI    C,0             ; C = the icon's number
FNLOOP: LDA     FMCOUNT
        CMP     C
        RZ                      ; all done
        PUSH    B
        MOV     A,C
        CALL    FMENTRY         ; its directory entry
        LXI     D,NAMEBUF
        CALL    NAMETEXT        ; its name as text (DE ends at the 0)
        MOV     A,E
        SUI     LOW NAMEBUF
        MOV     B,A             ; B = how long it is
        POP     D               ; E = the icon's number
        PUSH    D
        PUSH    B
        MOV     A,E
        CALL    FMCELL          ; H = the icon's top row, L = its first column
        POP     B
        MOV     A,H             ; the name is on its 4th row...
        ADI     3
        MOV     H,A
        MVI     A,FMCELLW       ; ...in the middle: (13 - length) / 2 in
        SUB     B
        ORA     A
        RAR
        ADD     L
        MOV     L,A
        CALL    VADDR           ; HL = where in video memory
        POP     D               ; E = the icon's number again
        PUSH    D
        LDA     FMSEL
        CMP     E
        MVI     C,0             ; C = bit 7 for its characters:
        JNZ     FNSHOW
        MVI     C,INVERSE       ; the chosen one is in inverse video
FNSHOW: LXI     D,NAMEBUF
FNCHAR: LDAX    D
        ORA     A
        JZ      FNNEXT
        ORA     C
        MOV     M,A
        INX     H
        INX     D
        JMP     FNCHAR
FNNEXT: POP     B
        INR     C
        JMP     FNLOOP

; FMHIT: the icon at row H, column L: NC and A = its number, or CY if there is no icon
; there. Changes A, B, C, HL.
FMHIT:  MOV     A,H
        SUI     FMTOP
        RC                      ; above the icons
        MVI     B,0             ; B = the row of icons
FHROW:  CPI     FMCELLH
        JC      FHINROW
        SUI     FMCELLH
        INR     B
        JMP     FHROW
FHINROW: CPI    FMCELLH-1
        JNC     FHNONE          ; the empty row under the names
        MOV     A,L
        SUI     1
        RC                      ; column 0, left of the icons
        MVI     C,0             ; C = the column of icons
FHCOL:  CPI     FMCELLW
        JC      FHINCOL
        SUI     FMCELLW
        INR     C
        JMP     FHCOL
FHINCOL: MOV    A,C
        CPI     FMCOLS
        JNC     FHNONE          ; right of the last column
        MOV     A,B             ; its number: 6 * row + column...
        ADD     A
        ADD     B
        ADD     A
        ADD     C
        LXI     H,FMCOUNT       ; ...if there is a file with that number
        CMP     M
        CMC
        RET
FHNONE: STC
        RET

; FMCELL: where icon number A is on the screen: H = its top row, L = the first column
; of its 13. Changes A, B.
FMCELL: MVI     H,FMTOP
        MVI     L,1
FCROW:  CPI     FMCOLS          ; a row down for every 6
        JC      FCCOL
        SUI     FMCOLS
        MOV     B,A
        MOV     A,H
        ADI     FMCELLH
        MOV     H,A
        MOV     A,B
        JMP     FCROW
FCCOL:  ORA     A               ; then across
        RZ
        MOV     B,A
        MOV     A,L
        ADI     FMCELLW
        MOV     L,A
        MOV     A,B
        DCR     A
        JMP     FCCOL

; FMENTRY: HL = the directory entry of icon number A (from FMLIST). Changes A, DE.
FMENTRY: ADD    A
        MOV     E,A
        MVI     D,0
        LXI     H,FMLIST
        DAD     D
        MOV     E,M
        INX     H
        MOV     D,M
        XCHG
        RET

; VADDR: HL = where row H, column L is in video memory. Changes A, DE.
VADDR:  PUSH    H
        MOV     A,H
        CALL    ROWSTART
        POP     D               ; E = the column
        MVI     D,0
        DAD     D
        RET

; The pictures: 3 rows of 8 characters. A program is a double box with a "play"
; sign; a document is a page with a line of text.
PROG_ICON:  DB  G_DTL,G_DH,G_DH,G_DH,G_DH,G_DH,G_DH,G_DTR
            DB  G_DV,' ',' ',G_PLAY,' ',' ',' ',G_DV
            DB  G_DBL,G_DH,G_DH,G_DH,G_DH,G_DH,G_DH,G_DBR
DOC_ICON:   DB  G_TL,G_H,G_H,G_H,G_H,G_H,G_H,G_TR
            DB  G_V,' ',G_DH,G_DH,G_DH,G_DH,' ',G_V
            DB  G_BL,G_H,G_H,G_H,G_H,G_H,G_H,G_BR

; Messages
FMTITLE_MSG: DB '8080 OS  -  Files',0
FMEXIT_MSG: DB  '[ Exit ]',0
FMHELP_MSG: DB  'Click a file (or choose one with the arrows and press Enter).  Esc leaves.',0
FMBACK_MSG: DB  'Press a key or click to go back to the files.',0
NOARGS:     DB  0               ; an empty argument list
EDIT_NAME:  DB  'EDIT    COM'   ; the editor's name, as the directory has it
