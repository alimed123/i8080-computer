; EDIT - a full-screen text editor.
;
;   EDIT NAME.TXT       edit a file (or start a new one, if it is not on the disk)
;
; Type to put text in; Enter starts a new line; Backspace and Delete take text out.
; The arrow keys, Home, End, Page Up and Page Down move the cursor, and a click puts
; it where you click. Ctrl+S saves the file. Esc leaves (asking first, if there are
; changes that are not saved).
;
; How it works. The text is in one block of memory, with a gap at the cursor (a "gap
; buffer"): the text before the cursor is at the start of the block, the text after it
; at the end. Typing puts characters into the gap, so no other text has to move; moving
; the cursor moves characters from one side of the gap to the other.
; In memory a line ends with just LF. If the file had CR LF line ends (or is new: CP/M
; text files have them), every LF gets its CR back when the file is saved.
; The screen is drawn by writing video memory directly, which is much faster than
; printing, and only the rows that changed are drawn again.

SYS_PUTS    EQU 0043H           ; print the text at HL
SYS_NEWLINE EQU 0049H           ; move to the start of the next line
SYS_GETCHAR EQU 004CH           ; wait for a key; it comes back in A
SYS_KEYHIT  EQU 0052H           ; A = keys waiting (Z if none)
SYS_CLICK   EQU 005BH           ; a click? NZ: yes, at H = row, L = column
SYS_CLS     EQU 005EH           ; clear the screen
SYS_GOTOXY  EQU 0061H           ; the cursor to row H, column L
SYS_FLOAD   EQU 0064H           ; load the file named at HL to DE, if at most BC bytes
SYS_FSAVE   EQU 0067H           ; save BC bytes from DE as the file named at HL
SYS_ERRMSG  EQU 0070H           ; HL = the message for error number A
E_NOFILE    EQU 3               ; error numbers: no such file...
E_NAME      EQU 4               ; ...not a good name...
E_TOOBIG    EQU 7               ; ...it does not fit

; Keys: the ones that type nothing send codes from 80H up
K_UP    EQU     80H
K_DOWN  EQU     81H
K_LEFT  EQU     82H
K_RIGHT EQU     83H
K_HOME  EQU     84H
K_END   EQU     85H
K_PGUP  EQU     86H
K_PGDN  EQU     87H
K_DEL   EQU     88H
BS      EQU     08H             ; Backspace
TAB     EQU     09H
LF      EQU     0AH
CR      EQU     0DH             ; Enter
CTRL_S  EQU     13H
ESC     EQU     1BH
DEL     EQU     7FH             ; (some keyboards send this for Backspace)

; The screen
SCREEN  EQU     0E000H          ; video memory: 80 x 25 characters, row by row
COLS    EQU     80
ROWS    EQU     25
INVERSE EQU     80H             ; bit 7 of a character: inverse video
TEXTROWS EQU    ROWS-2          ; the text is on rows 1-23; row 0 is the title
STATUS  EQU     SCREEN+(ROWS-1)*COLS  ; and row 24 the status line

; The text and its gap, from BUF up to just below video memory. (BUFEND's low byte
; must be 00H: see ATEND.)
BUF     EQU     3000H
BUFEND  EQU     SCREEN

        ORG     2100H           ; RUN loads programs here

; The file's name: the first word of the arguments (DE points to them).
START:  LXI     H,NAME
        MVI     B,12            ; NAME.EXT has at most 12 characters
STNAME: LDAX    D
        ORA     A
        JZ      STNEND
        CPI     ' '
        JZ      STNEND
        MOV     C,A
        MOV     A,B
        ORA     A
        JZ      BADNAME         ; too long
        MOV     M,C
        INX     H
        INX     D
        DCR     B
        JMP     STNAME
STNEND: MVI     M,0
        MOV     A,B
        CPI     12
        JZ      USAGE           ; no name at all

; Load the file, or start a new one.
        XRA     A
        STA     CRLF
        LXI     H,NAME
        LXI     D,BUF
        LXI     B,BUFEND-BUF
        CALL    SYS_FLOAD       ; HL = its length
        JNC     LOADED
        CPI     E_NOFILE
        JNZ     FAILED
        MVI     A,1             ; a new file: it gets CR LF line ends
        STA     CRLF
        LXI     H,0
        SHLD    NLINES
        LXI     H,NEW_MSG
        SHLD    MSG
        LXI     H,0
        JMP     READY
LOADED: CALL    STRIP           ; lines end with just LF now; HL = the length
        PUSH    H
        XCHG
        LHLD    NLINES          ; is there room to give every line its CR back,
        DAD     D               ; and to type a little?
        LXI     D,BUFEND-BUF-1
        CALL    CMPHD
        POP     H
        JNC     BIGFILE
        PUSH    H
        LXI     H,0
        SHLD    MSG
        POP     H

; HL = the length of the text, which is at BUF. It goes to the end of the block, after
; the gap; the cursor is at the start.
READY:  MOV     B,H
        MOV     C,L
        XCHG                    ; AFTER = BUFEND - the length
        LXI     H,BUFEND
        MOV     A,L
        SUB     E
        MOV     L,A
        MOV     A,H
        SBB     D
        MOV     H,A
        SHLD    AFTER
        LXI     H,BUF           ; copy it, the last byte first (the two may overlap)
        DAD     B
        LXI     D,BUFEND
        CALL    COPYDN
        LXI     H,BUF
        SHLD    GAP
        SHLD    TOP
        LXI     H,1
        SHLD    LINENO
        SHLD    TOPLINE
        LXI     H,0
        SHLD    LEFT
        XRA     A
        STA     DIRTY
        STA     VERT
        MVI     A,2             ; draw everything
        STA     REDRAW
        CALL    SYS_CLS

; The main loop: show the text, then wait for a key or a click, and do what it says.
MAIN:   CALL    VIEW            ; scroll, if the cursor has gone off the screen
        CALL    DRAW
WAITIN: CALL    SYS_KEYHIT
        JNZ     KEY
        CALL    SYS_CLICK       ; H = row, L = column
        JNZ     CLICK
        HLT                     ; nothing yet: sleep until the next interrupt
        JMP     WAITIN

KEY:    CALL    SYS_GETCHAR
        LXI     H,0             ; a key clears the message
        SHLD    MSG
        CPI     K_UP
        JZ      DOUP
        CPI     K_DOWN
        JZ      DODOWN
        CPI     K_PGUP
        JZ      DOPGUP
        CPI     K_PGDN
        JZ      DOPGDN
        LXI     H,VERT          ; any other key: up and down start from the new column
        MVI     M,0
        CPI     K_LEFT
        JZ      DOLEFT
        CPI     K_RIGHT
        JZ      DORIGHT
        CPI     K_HOME
        JZ      DOHOME
        CPI     K_END
        JZ      DOEND
        CPI     K_DEL
        JZ      DODEL
        CPI     BS
        JZ      DOBACK
        CPI     DEL
        JZ      DOBACK
        CPI     CR
        JZ      DOENTER
        CPI     CTRL_S
        JZ      DOSAVE
        CPI     ESC
        JZ      DOQUIT
        CPI     TAB
        JZ      DOTYPE
        CPI     ' '
        JC      MAIN            ; other control keys do nothing
        CPI     DEL
        JNC     MAIN            ; nor do other keys from 80H up
DOTYPE: CALL    INSERT
        JMP     MAIN
DOENTER: MVI    A,LF
        JMP     DOTYPE
DOLEFT: CALL    MLEFT
        JMP     MAIN
DORIGHT: CALL   MRIGHT
        JMP     MAIN
DOHOME: CALL    HOME
        JMP     MAIN
DOEND:  CALL    ENDL
        JMP     MAIN
DODEL:  CALL    DELETE
        JMP     MAIN
DOBACK: CALL    BACKSP
        JMP     MAIN
DOUP:   CALL    KEEPX
        CALL    UP
        JMP     MAIN
DODOWN: CALL    KEEPX
        CALL    DOWN
        JMP     MAIN
DOPGUP: CALL    KEEPX
        MVI     B,TEXTROWS-1    ; a screenful of lines, less one
PGUPLP: PUSH    B
        CALL    UP
        POP     B
        DCR     B
        JNZ     PGUPLP
        JMP     MAIN
DOPGDN: CALL    KEEPX
        MVI     B,TEXTROWS-1
PGDNLP: PUSH    B
        CALL    DOWN
        POP     B
        DCR     B
        JNZ     PGDNLP
        JMP     MAIN
DOSAVE: CALL    SAVE
        JMP     MAIN

; Esc: leave. With changes that are not saved, ask first.
DOQUIT: LDA     DIRTY
        ORA     A
        JZ      QUIT
        LXI     H,ASK_MSG       ; "Save the changes? ..."
        SHLD    MSG
        CALL    DRAW
QASK:   CALL    SYS_GETCHAR
        ANI     0DFH            ; (y -> Y, n -> N)
        CPI     'Y'
        JZ      QSAVE
        CPI     'N'
        JZ      QUIT
        CPI     ESC
        JNZ     QASK            ; anything else: wait for an answer
        LXI     H,0             ; Esc: go on editing
        SHLD    MSG
        JMP     MAIN
QSAVE:  CALL    SAVE
        JC      MAIN            ; it was not saved: the message says why
QUIT:   JMP     SYS_CLS         ; an empty screen, and back to the shell

; A click: the cursor goes where it was clicked (or as near as the text goes).
CLICK:  MOV     A,H
        ORA     A
        JZ      MAIN            ; on the title row: nothing
        CPI     ROWS-1
        JNC     MAIN            ; on the status line: nothing
        PUSH    H               ; (L = the column)
        DCR     A               ; A = the text row (0-22)...
        MOV     E,A
        MVI     D,0
        LHLD    TOPLINE         ; ...so this is the line clicked on
        DAD     D
        SHLD    TARGET
        CALL    HOME
CKLINE: LHLD    TARGET          ; go to that line
        XCHG
        LHLD    LINENO
        CALL    CMPHD           ; CY if LINENO < TARGET
        JC      CKDOWN
        MOV     A,L
        CMP     E
        JNZ     CKUP
        MOV     A,H
        CMP     D
        JZ      CKCOL           ; on it
CKUP:   CALL    MLEFT           ; up a line, to its start
        CALL    HOME
        JMP     CKLINE
CKDOWN: CALL    ENDL            ; down a line
        CALL    MRIGHT
        JNC     CKLINE
        CALL    HOME            ; (no more lines: the last one will do)
CKCOL:  POP     H               ; then along it, to the column clicked on
        MOV     E,L
        MVI     D,0
        LHLD    LEFT
        DAD     D
        SHLD    WANTX
        XRA     A
        STA     VERT
        CALL    GOCOL
        JMP     MAIN

;---------------------------------------------------------------------
; The text and the cursor
;---------------------------------------------------------------------

; ATSTART: Z if the cursor is at the start of the text. Changes A, HL.
ATSTART: LHLD   GAP
        MOV     A,L
        CPI     LOW BUF
        RNZ
        MOV     A,H
        CPI     HIGH BUF
        RET

; ATEND: Z if the cursor is at the end of the text. AFTER reaches BUFEND (E000H) only
; at the very end, so its high byte tells. Changes A.
ATEND:  LDA     AFTER+1
        CPI     HIGH BUFEND
        RET

; MLEFT: the cursor one character left: the character before it moves to the other side
; of the gap. CY if it is at the start already. Changes A, HL.
MLEFT:  CALL    ATSTART
        STC
        RZ
        LHLD    GAP
        DCX     H
        SHLD    GAP
        MOV     A,M             ; the character...
        LHLD    AFTER
        DCX     H
        SHLD    AFTER
        MOV     M,A             ; ...is after the gap now
        CPI     LF
        JNZ     MLDONE
        LHLD    LINENO          ; over a line end: on the line above
        DCX     H
        SHLD    LINENO
MLDONE: ORA     A               ; NC: it moved
        RET

; MRIGHT: the cursor one character right. CY if it is at the end already. Changes A, HL.
MRIGHT: CALL    ATEND
        STC
        RZ
        LHLD    AFTER
        MOV     A,M
        INX     H
        SHLD    AFTER
        LHLD    GAP
        MOV     M,A
        INX     H
        SHLD    GAP
        CPI     LF
        JNZ     MRDONE
        LHLD    LINENO          ; over a line end: on the line below
        INX     H
        SHLD    LINENO
MRDONE: ORA     A
        RET

; INSERT: put the character in A into the text at the cursor; the cursor goes past it.
; There must be room for it, and for a CR for every line when the file is saved: if
; not, a message says so and nothing is put in. Changes A, BC, DE, HL.
INSERT: MOV     C,A
        LHLD    GAP             ; DE = the room left: AFTER - GAP
        XCHG
        LHLD    AFTER
        MOV     A,L
        SUB     E
        MOV     E,A
        MOV     A,H
        SBB     D
        MOV     D,A
        LHLD    NLINES          ; it must be at least NLINES + 2
        INX     H
        INX     H
        XCHG
        CALL    CMPHD
        JC      NOROOM
        LHLD    GAP
        MOV     M,C
        INX     H
        SHLD    GAP
        MVI     A,1
        STA     DIRTY
        MOV     A,C
        CPI     LF
        JNZ     MARK1           ; (its line on the screen must be drawn again)
        LHLD    LINENO          ; a new line
        INX     H
        SHLD    LINENO
        LHLD    NLINES
        INX     H
        SHLD    NLINES
        JMP     MARK2           ; (the lines below it move down)
NOROOM: LXI     H,ROOM_MSG
        SHLD    MSG
        RET

; BACKSP: take out the character before the cursor, if there is one. Changes A, HL.
BACKSP: CALL    ATSTART
        RZ
        LHLD    GAP
        DCX     H
        SHLD    GAP
        MOV     A,M
        CPI     LF
        JNZ     TAKEN
        LHLD    LINENO          ; a line end: this line joins the one above
        DCX     H
        SHLD    LINENO
        JMP     TAKEN

; DELETE: take out the character at the cursor, if there is one. Changes A, HL.
DELETE: CALL    ATEND
        RZ
        LHLD    AFTER
        MOV     A,M
        INX     H
        SHLD    AFTER
TAKEN:  PUSH    PSW             ; A = the character taken out
        MVI     A,1
        STA     DIRTY
        POP     PSW
        CPI     LF
        JNZ     MARK1
        LHLD    NLINES          ; a line end: one line less
        DCX     H
        SHLD    NLINES
        JMP     MARK2

; MARK1: the cursor's row must be drawn again. MARK2: all the text rows must. Changes A.
MARK1:  LDA     REDRAW
        ORA     A
        RNZ                     ; (already more than that)
        INR     A
        STA     REDRAW
        RET
MARK2:  MVI     A,2
        STA     REDRAW
        RET

; HOME: to the start of the line. Changes A, HL.
HOME:   CALL    ATSTART
        RZ
        LHLD    GAP
        DCX     H
        MOV     A,M
        CPI     LF
        RZ                      ; a line end just before it: this is the start
        CALL    MLEFT
        JMP     HOME

; ENDL: to the end of the line. Changes A, HL.
ENDL:   CALL    ATEND
        RZ
        LHLD    AFTER
        MOV     A,M
        CPI     LF
        RZ
        CALL    MRIGHT
        JMP     ENDL

; KEEPX: before going up or down: remember the cursor's column in WANTX, unless the
; last key went up or down too (then keep the one remembered, so going through a short
; line does not lose it). Changes A, BC, DE, HL.
KEEPX:  LDA     VERT
        ORA     A
        RNZ
        INR     A
        STA     VERT
        CALL    CURCOL
        SHLD    WANTX
        RET

; UP: to the line above, at column WANTX (or its end, if it is shorter). Nothing on the
; first line. Changes A, BC, DE, HL.
UP:     LHLD    LINENO
        DCX     H
        MOV     A,H
        ORA     L
        RZ
        CALL    HOME
        CALL    MLEFT           ; the end of the line above...
        CALL    HOME            ; ...its start...
        JMP     GOCOL           ; ...and along it

; DOWN: to the line below, at column WANTX (or its end). On the last line: to its end.
; Changes A, BC, DE, HL.
DOWN:   CALL    ENDL
        CALL    MRIGHT          ; over the line end (CY: there is none)
        RC
        JMP     GOCOL

; GOCOL: from the start of a line, right to column WANTX, or to the end of the line if
; it is shorter. (A tab is not split: the cursor stops in front of it.)
; Changes A, BC, HL.
GOCOL:  LXI     B,0             ; BC = the cursor's column
GCLOOP: CALL    ATEND
        RZ
        LHLD    AFTER
        MOV     A,M             ; the next character
        CPI     LF
        RZ                      ; the end of the line
        PUSH    B
        CALL    NEXTCOL         ; BC = the column after it
        LHLD    WANTX           ; past WANTX?
        MOV     A,L
        SUB     C
        MOV     A,H
        SBB     B               ; CY if WANTX < BC
        POP     H               ; (forget the column before it)
        RC                      ; yes: stay in front of it
        CALL    MRIGHT
        JMP     GCLOOP

; NEXTCOL: BC = the column after character A, when A is at column BC: one more, or for
; a tab, the next multiple of 8. Changes A.
NEXTCOL: CPI    TAB
        JZ      NCTAB
        INX     B
        RET
NCTAB:  MOV     A,C
        ORI     7
        MOV     C,A
        INX     B
        RET

; LSTART: HL = the start of the cursor's line. Changes A.
LSTART: LHLD    GAP
LSLOOP: MOV     A,L
        CPI     LOW BUF
        JNZ     LSBACK
        MOV     A,H
        CPI     HIGH BUF
        RZ                      ; the start of the text
LSBACK: DCX     H
        MOV     A,M
        CPI     LF
        JNZ     LSLOOP
        INX     H               ; just after a line end
        RET

; CURCOL: HL = the cursor's column (0 = the first), counting tabs. Changes A, BC, DE.
CURCOL: CALL    LSTART
        XCHG
        LHLD    GAP
        XCHG                    ; HL = the start of the line, DE = the cursor
        LXI     B,0
CCLOOP: MOV     A,L
        CMP     E
        JNZ     CCNEXT
        MOV     A,H
        CMP     D
        JZ      CCDONE
CCNEXT: MOV     A,M
        INX     H
        CALL    NEXTCOL
        JMP     CCLOOP
CCDONE: MOV     H,B
        MOV     L,C
        RET

;---------------------------------------------------------------------
; The screen
;---------------------------------------------------------------------

; VIEW: scroll so the cursor is on the screen: TOP and TOPLINE (up and down), LEFT
; (sideways). Sets CCOL, the cursor's column. Changes A, BC, DE, HL.
VIEW:   LHLD    TOPLINE
        XCHG
        LHLD    LINENO          ; HL = the cursor's line, DE = the top line
        CALL    CMPHD
        JNC     VWDOWN
        SHLD    TOPLINE         ; above the screen: its line is the top line now
        CALL    LSTART
        SHLD    TOP
        CALL    MARK2
        JMP     VWSIDE
VWDOWN: MOV     A,L             ; HL = its row: LINENO - TOPLINE
        SUB     E
        MOV     L,A
        MOV     A,H
        SBB     D
        MOV     H,A
        LXI     D,TEXTROWS      ; below the screen?
        CALL    CMPHD
        JC      VWSIDE          ; no
        LXI     D,-(TEXTROWS-1) ; yes: the top line goes down this many lines
        DAD     D
        CALL    MARK2
VWNEXT: PUSH    H
        LHLD    TOP             ; past the end of the top line (it is above the
VWSKIP: MOV     A,M             ; cursor, so before the gap)
        INX     H
        CPI     LF
        JNZ     VWSKIP
        SHLD    TOP
        LHLD    TOPLINE
        INX     H
        SHLD    TOPLINE
        POP     H
        DCX     H
        MOV     A,H
        ORA     L
        JNZ     VWNEXT
VWSIDE: CALL    CURCOL          ; HL = the cursor's column
        SHLD    CCOL
        XCHG
        LHLD    LEFT
        XCHG                    ; HL = the column, DE = LEFT
        CALL    CMPHD
        JNC     VWRIGHT
        MOV     A,L             ; left of the screen: it starts at the column's
        ANI     0F8H            ; multiple of 8 now
        MOV     L,A
        SHLD    LEFT
        JMP     MARK2
VWRIGHT: PUSH   H               ; right of it: column >= LEFT + 80?
        LXI     H,COLS
        DAD     D
        XCHG
        POP     H
        CALL    CMPHD
        RC                      ; no
        MOV     A,L             ; yes: the cursor goes near the right edge
        ANI     0F8H
        MOV     L,A
        LXI     D,-(COLS-8)
        DAD     D
        SHLD    LEFT
        JMP     MARK2

; DRAW: the title, the text rows that need it (REDRAW), the status line, and the cursor.
DRAW:   CALL    TITLE
        LDA     REDRAW
        ORA     A
        JZ      DRSTAT          ; no text rows
        CPI     2
        JZ      DRALL
        CALL    CURROW          ; just the cursor's row
        CALL    ROWADDR
        CALL    LSTART
        CALL    DRAWLN
        JMP     DRSTAT
DRALL:  LHLD    TOP             ; every row, from the top line down
        LXI     D,SCREEN+COLS
        MVI     B,TEXTROWS
DRROW:  PUSH    B
        CALL    DRAWLN
        POP     B
        DCR     B
        JNZ     DRROW
DRSTAT: XRA     A
        STA     REDRAW
        CALL    STATLN
        CALL    CURROW          ; the cursor: its row...
        MOV     H,A
        LDA     LEFT            ; ...and its column on the screen (VIEW made it 0-79)
        MOV     B,A
        LDA     CCOL
        SUB     B
        MOV     L,A
        JMP     SYS_GOTOXY

; CURROW: A = the cursor's row on the screen, LINENO - TOPLINE + 1 (VIEW made it 1-23).
; Changes B.
CURROW: LDA     TOPLINE
        MOV     B,A
        LDA     LINENO
        SUB     B
        INR     A
        RET

; ROWADDR: DE = where screen row A starts in video memory: SCREEN + 80 * A. Changes HL.
ROWADDR: MOV    L,A
        MVI     H,0
        DAD     H               ; 16 * A...
        DAD     H
        DAD     H
        DAD     H
        MOV     D,H
        MOV     E,L
        DAD     H               ; ...64 * A...
        DAD     H
        DAD     D               ; ...together 80 * A
        LXI     D,SCREEN
        DAD     D
        XCHG
        RET

; DRAWLN: draw the line that starts at HL (in the text; it may be at the gap) on the
; screen row at DE, from column LEFT. HL = the start of the next line, DE = the next
; row. Changes A, BC.
DRAWLN: PUSH    D               ; (for the next row, at the end)
        LDA     LEFT            ; first skip LEFT columns: BC counts them down
        MOV     C,A
        LDA     LEFT+1
        MOV     B,A
DLSKIP: MOV     A,B
        ORA     C
        JZ      DLSHOW          ; all skipped
        CALL    GAPSKIP
        JZ      DLBLANK         ; the end of the text
        MOV     A,M
        CPI     LF
        JZ      DLBLANK         ; the line ends before the screen starts
        INX     H
        DCX     B
        CPI     TAB
        JNZ     DLSKIP
DLSKTB: MOV     A,C             ; a tab: on to a multiple of 8 (LEFT is one, so BC
        ANI     7               ; gets there too)
        JZ      DLSKIP
        DCX     B
        JMP     DLSKTB
DLBLANK: MVI    C,COLS          ; nothing of this line shows: a blank row
        JMP     DLPAD
DLSHOW: MVI     C,COLS          ; C = the columns left on the row
DLNEXT: CALL    GAPSKIP
        JZ      DLPAD           ; the end of the text
        MOV     A,M
        CPI     LF
        JZ      DLPAD           ; the end of the line
        INX     H
        CPI     TAB
        JZ      DLTAB
        CPI     ' '
        JC      DLODD
        CPI     DEL
        JC      DLPUT
DLODD:  MVI     A,'?'+INVERSE   ; a character that cannot be shown
DLPUT:  STAX    D
        INX     D
        DCR     C
        JNZ     DLNEXT
        JMP     DLREST          ; the row is full
DLTAB:  MVI     A,' '           ; spaces to the next multiple of 8 (C counts down
        STAX    D               ; from 80, a multiple of 8 too)
        INX     D
        DCR     C
        JZ      DLREST
        MOV     A,C
        ANI     7
        JNZ     DLTAB
        JMP     DLNEXT
DLPAD:  MVI     A,' '           ; the rest of the row is empty (C > 0 here)
DLPDLP: STAX    D
        INX     D
        DCR     C
        JNZ     DLPDLP
        CALL    GAPSKIP         ; and step over the line end, if there is one
        JZ      DLEND
        INX     H
        JMP     DLEND
DLREST: CALL    GAPSKIP         ; the row is full: skip the rest of the line
        JZ      DLEND
        MOV     A,M
        INX     H
        CPI     LF
        JNZ     DLREST
DLEND:  POP     D               ; DE = the next row
        PUSH    H
        LXI     H,COLS
        DAD     D
        XCHG
        POP     H
        RET

; GAPSKIP: if HL is at the gap, HL = the text after it. Then Z if HL is at the end of the
; text (only there does a pointer reach BUFEND, E000H). Changes A.
GAPSKIP: LDA    GAP
        CMP     L
        JNZ     GSEND
        LDA     GAP+1
        CMP     H
        JNZ     GSEND
        LHLD    AFTER
GSEND:  MOV     A,H
        CPI     HIGH BUFEND
        RET

; TITLE: row 0, in inverse video: EDIT, the file's name, and whether it has changed.
TITLE:  LXI     H,SCREEN
        CALL    INVROW
        LXI     D,SCREEN+1
        LXI     H,TITLE_MSG
        CALL    VPUTS
        LXI     H,NAME
        CALL    VPUTS
        LDA     DIRTY
        ORA     A
        RZ
        LXI     H,CHANGED_MSG
        JMP     VPUTS

; STATLN: the status line (row 24, in inverse video): a message (or the keys to use),
; and where the cursor is.
STATLN: LXI     H,STATUS
        CALL    INVROW
        LXI     D,STATUS+1
        LHLD    MSG
        MOV     A,H
        ORA     L
        JNZ     SLSHOW
        LXI     H,HELP_MSG
SLSHOW: CALL    VPUTS
        LXI     D,STATUS+COLS-20
        LXI     H,LINE_MSG      ; "Line 12  Col 5"
        CALL    VPUTS
        LHLD    LINENO
        CALL    VDEC
        LXI     H,COL_MSG
        CALL    VPUTS
        LHLD    CCOL
        INX     H               ; (counted from 1 here)
        JMP     VDEC

; INVROW: fill the screen row at HL with spaces in inverse video. Changes A, B, HL.
INVROW: MVI     B,COLS
        MVI     A,' '+INVERSE
IRLOOP: MOV     M,A
        INX     H
        DCR     B
        JNZ     IRLOOP
        RET

; VPUTS: write the text at HL (up to a 0) on the screen at DE, in inverse video. DE moves
; on past it. Changes A, HL.
VPUTS:  MOV     A,M
        ORA     A
        RZ
        ORI     INVERSE
        STAX    D
        INX     H
        INX     D
        JMP     VPUTS

; VDEC: write HL as a decimal number on the screen at DE, in inverse video. DE moves on
; past it. Changes A, BC, HL.
VDEC:   XCHG
        SHLD    VPTR
        XCHG
        MVI     B,0             ; B: not 0 once a digit has been written
        LXI     D,-10000
        CALL    VDIGIT
        LXI     D,-1000
        CALL    VDIGIT
        LXI     D,-100
        CALL    VDIGIT
        LXI     D,-10
        CALL    VDIGIT
        MVI     B,1             ; the last digit, even if it is 0
        LXI     D,-1
        CALL    VDIGIT
        LHLD    VPTR
        XCHG
        RET

; VDIGIT: one digit of HL: how many times the power of ten -DE goes into it (taken off
; HL). Written at VPTR, unless it is a 0 before any other digit. Changes A, C.
VDIGIT: MVI     C,'0'-1
VDLOOP: INR     C
        DAD     D               ; take the power of ten off (CY: it was there to take)
        JC      VDLOOP
        MOV     A,L             ; one too many: put it back
        SUB     E
        MOV     L,A
        MOV     A,H
        SBB     D
        MOV     H,A
        MOV     A,C
        CPI     '0'
        JNZ     VDPUT
        MOV     A,B
        ORA     A
        RZ                      ; a leading 0
VDPUT:  MVI     B,1
        PUSH    H
        LHLD    VPTR
        MOV     A,C
        ORI     INVERSE
        MOV     M,A
        INX     H
        SHLD    VPTR
        POP     H
        RET

;---------------------------------------------------------------------
; Loading and saving
;---------------------------------------------------------------------

; SAVE: save the text as the file NAME. MSG says how it went; CY if it failed.
; It must be in one piece for that: the text after the gap moves down to close it, and
; afterwards back up again.
SAVE:   LHLD    GAP
        SHLD    SVGAP
        XCHG                    ; DE = the gap: the text after it goes here
        LHLD    AFTER
        MVI     A,LOW BUFEND    ; BC = how much text is after the gap
        SUB     L
        MOV     C,A
        MVI     A,HIGH BUFEND
        SBB     H
        MOV     B,A
        CALL    COPYUP          ; (DE ends at the end of the text)
        XCHG
        SHLD    TEXTEND
        LDA     CRLF
        ORA     A
        CNZ     ADDCRS          ; every LF gets its CR back
        LHLD    TEXTEND         ; BC = the length
        LXI     D,-BUF
        DAD     D
        MOV     B,H
        MOV     C,L
        LXI     D,BUF
        LXI     H,NAME
        CALL    SYS_FSAVE
        PUSH    PSW             ; (CY, and the error number)
        LDA     CRLF            ; take the CRs out again
        ORA     A
        CNZ     REMCRS
        LHLD    SVGAP           ; and open the gap at the cursor again:
        XCHG                    ; BC = the text after it
        LHLD    TEXTEND
        MOV     A,L
        SUB     E
        MOV     C,A
        MOV     A,H
        SBB     D
        MOV     B,A
        LXI     D,BUFEND        ; it goes back to the end, the last byte first
        CALL    COPYDN
        XCHG
        SHLD    AFTER
        LHLD    SVGAP
        SHLD    GAP
        POP     PSW
        JC      SVFAIL
        XRA     A               ; saved (and NC)
        STA     DIRTY
        LXI     H,SAVED_MSG
        SHLD    MSG
        RET
SVFAIL: CALL    SYS_ERRMSG      ; HL = what went wrong
        SHLD    MSG
        STC
        RET

; ADDCRS: put a CR in front of every LF in the text BUF..TEXTEND (there is room after it:
; INSERT made sure). TEXTEND moves on by NLINES. Changes A, DE, HL.
ADDCRS: LHLD    NLINES
        XCHG
        LHLD    TEXTEND
        DAD     D               ; the new end
        PUSH    H
        XCHG                    ; DE = where the bytes go, HL = where they come from:
        LHLD    TEXTEND         ; both work down from the end
ACLOOP: MOV     A,L             ; when the two meet, every LF has its CR
        CMP     E
        JNZ     ACNEXT
        MOV     A,H
        CMP     D
        JZ      ACDONE
ACNEXT: DCX     H
        DCX     D
        MOV     A,M
        STAX    D
        CPI     LF
        JNZ     ACLOOP
        DCX     D
        MVI     A,CR
        STAX    D
        JMP     ACLOOP
ACDONE: POP     H
        SHLD    TEXTEND
        RET

; REMCRS: take the CRs out of the text BUF..TEXTEND again. TEXTEND moves back.
; Changes A, BC, DE, HL.
REMCRS: LHLD    TEXTEND
        LXI     D,-BUF
        DAD     D
        CALL    STRIP
        LXI     D,BUF
        DAD     D
        SHLD    TEXTEND
        RET

; STRIP: take every CR out of the text at BUF (HL bytes long), so lines end with just
; LF. HL = the new length. NLINES = how many LFs there are; CRLF = 1 if there was a CR.
; Changes A, BC, DE.
STRIP:  XCHG                    ; DE = the bytes still to look at
        LXI     H,0
        SHLD    NLINES
        LXI     B,BUF           ; BC = the next byte to look at...
        LXI     H,BUF           ; ...and HL = where it goes
STLOOP: MOV     A,D
        ORA     E
        JZ      STEND
        DCX     D
        LDAX    B
        INX     B
        CPI     CR
        JZ      STCR
        MOV     M,A
        INX     H
        CPI     LF
        JNZ     STLOOP
        PUSH    H
        LHLD    NLINES
        INX     H
        SHLD    NLINES
        POP     H
        JMP     STLOOP
STCR:   MVI     A,1
        STA     CRLF
        JMP     STLOOP
STEND:  LXI     D,-BUF          ; HL = the new length
        DAD     D
        RET

; COPYUP: copy BC bytes from HL to DE, the first byte first (to move bytes down in
; memory). HL and DE end just after them. Changes A, BC.
COPYUP: MOV     A,B
        ORA     C
        RZ
        MOV     A,M
        STAX    D
        INX     H
        INX     D
        DCX     B
        JMP     COPYUP

; COPYDN: copy the BC bytes just below HL to just below DE, the last byte first (to
; move bytes up in memory). HL and DE end at the first of them. Changes A, BC.
COPYDN: MOV     A,B
        ORA     C
        RZ
        DCX     H
        DCX     D
        MOV     A,M
        STAX    D
        DCX     B
        JMP     COPYDN

; CMPHD: compare HL with DE (unsigned). CY if HL < DE. Changes A.
CMPHD:  MOV     A,L
        SUB     E
        MOV     A,H
        SBB     D
        RET

; Errors before the editing starts: a message, and back to the shell.
USAGE:  LXI     H,USAGE_MSG
        JMP     SAYEND
BIGFILE: LXI    H,BIG_MSG
        JMP     SAYEND
BADNAME: MVI    A,E_NAME
FAILED: CPI     E_TOOBIG
        JZ      BIGFILE
        CALL    SYS_ERRMSG      ; HL = what went wrong
SAYEND: CALL    SYS_PUTS
        JMP     SYS_NEWLINE     ; (it returns to the shell for us)

USAGE_MSG:  DB  'Use: EDIT name (for example EDIT NOTES.TXT)',0
BIG_MSG:    DB  'The file is too big to edit',0
TITLE_MSG:  DB  'EDIT  ',0
CHANGED_MSG: DB '  (changed)',0
HELP_MSG:   DB  'Ctrl+S save   Esc quit',0
NEW_MSG:    DB  'A new file',0
SAVED_MSG:  DB  'Saved',0
ROOM_MSG:   DB  'No more room',0
ASK_MSG:    DB  'Save the changes?  Y yes, N no, Esc go back',0
LINE_MSG:   DB  'Line ',0
COL_MSG:    DB  '  Col ',0

; Variables (they take no room in EDIT.COM: they are set before they are used)
NAME:   DS      13              ; the file's name, as text
GAP:    DS      2               ; the cursor: the text before it is BUF..GAP-1...
AFTER:  DS      2               ; ...and the text after it AFTER..BUFEND-1
NLINES: DS      2               ; how many LFs the text has
LINENO: DS      2               ; the cursor's line (1 = the first)
TOP:    DS      2               ; where the top row's line starts (before the gap)
TOPLINE: DS     2               ; and its number
LEFT:   DS      2               ; the first column shown (a multiple of 8)
CCOL:   DS      2               ; the cursor's column
WANTX:  DS      2               ; the column that up and down keep to
TARGET: DS      2               ; the line clicked on
TEXTEND: DS     2               ; SAVE: the end of the text, in one piece
SVGAP:  DS      2               ; SAVE: where the gap was
MSG:    DS      2               ; the status line's message (0: none)
VPTR:   DS      2               ; VDEC: where the next digit goes
DIRTY:  DS      1               ; not 0: changed since it was loaded or saved
CRLF:   DS      1               ; not 0: save with CR LF line ends
VERT:   DS      1               ; not 0: the last key went up or down
REDRAW: DS      1               ; 0: no text rows to draw, 1: the cursor's row, 2: all
PROGEND:                        ; (the end: it must be below BUF)
