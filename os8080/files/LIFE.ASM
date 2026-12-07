; LIFE - Conway's Game of Life on the whole screen: 80 x 24 cells.
;   LIFE     start from a random soup.  R: a new soup.  Any other key: back to the shell.
;
; Each cell lives or dies by how many of its 8 neighbours are alive: a live cell with
; 2 or 3 stays alive, a dead cell with exactly 3 comes alive, every other cell is dead
; in the next generation.
;
; The trick that keeps it quick on an 8080: each row of the grid is a 256-byte page,
; with the row in H and the column in L. The cells above and below are then just
; DCR H / INR H away, and left and right are DCR L / INR L. Rows 0 and 25 and columns
; 0 and 81 are a border that stays dead, so nothing needs checking at the edges.
; There are two grids: the next generation is worked out from the current one, then
; they swap.

SYS_GETCHAR EQU 004CH           ; wait for a key; it comes back in A
SYS_KEYHIT  EQU 0052H           ; A = keys waiting (Z if none)
SYS_UPTIME  EQU 0055H           ; HL = seconds since power-on, A = hundredths
SYS_PUTDEC  EQU 0046H           ; print HL as a decimal number
SYS_PUTS    EQU 0043H           ; print the text at HL
SYS_CLS     EQU 005EH           ; clear the screen
SYS_GOTOXY  EQU 0061H           ; move the cursor to row H, column L
CURCOL      EQU 20H             ; OUT FFH here hides the cursor
SCREEN      EQU 0E000H
STATUS      EQU SCREEN+24*80    ; the bottom row: the status line
GRIDA       EQU 30H             ; the two grids' first pages: 3000H-49FFH...
GRIDB       EQU 50H             ; ...and 5000H-69FFH (26 rows each)
ROWS        EQU 24
COLS        EQU 80
ALIVE       EQU 1CH             ; what a live cell looks like on the screen: a dot

        ORG     2100H           ; RUN loads programs here
        CALL    SYS_UPTIME      ; a seed for the random soup: the time
        MOV     H,A
        ORA     L
        JNZ     SEEDOK
        LXI     H,0ACE1H        ; (the generator must not start at 0)
SEEDOK: SHLD    SEED
NEWSOUP: CALL   SYS_CLS
        CALL    CLEAR
        CALL    SOUP
        LXI     H,0
        SHLD    GENS
        CALL    DRAW

LOOP:   CALL    SYS_KEYHIT
        JNZ     KEY
        CALL    STEP            ; the next generation...
        LDA     CURPG           ; ...becomes the current one
        MOV     B,A
        LDA     NXTPG
        STA     CURPG
        MOV     A,B
        STA     NXTPG
        LHLD    GENS
        INX     H
        SHLD    GENS
        CALL    DRAW
        JMP     LOOP

KEY:    CALL    SYS_GETCHAR
        ANI     0DFH            ; upper case
        CPI     'R'
        JZ      NEWSOUP
        CALL    SYS_CLS
        RET                     ; back to the shell

; STEP: work out the next generation (NXTPG) from the current one (CURPG).
; B = the neighbour count, C = how many pages on the other grid is, DE = the cell there.
STEP:   LDA     NXTPG
        MOV     B,A
        LDA     CURPG
        MOV     H,A
        ADI     ROWS+1
        STA     ENDPG           ; the page after the last row
        MOV     A,B
        SUB     H
        MOV     C,A             ; C = NXTPG - CURPG
        INR     H               ; row 1...
        MVI     L,1             ; ...column 1
CELL:   DCR     H               ; the row above
        DCR     L
        MOV     A,M             ; above left
        INR     L
        ADD     M               ; above
        INR     L
        ADD     M               ; above right
        INR     H
        ADD     M               ; right
        DCR     L
        DCR     L
        ADD     M               ; left
        INR     H
        ADD     M               ; below left
        INR     L
        ADD     M               ; below
        INR     L
        ADD     M               ; below right
        DCR     H
        DCR     L               ; back on the cell
        CPI     3
        JZ      BORN            ; 3 neighbours: alive, whatever it was
        CPI     2
        MVI     A,0             ; (MVI keeps the flags)
        JNZ     PUT             ; not 2 or 3: dead
        MOV     A,M             ; 2: it stays as it is
        JMP     PUT
BORN:   MVI     A,1
PUT:    MOV     B,A
        MOV     A,H             ; the same cell in the other grid
        ADD     C
        MOV     D,A
        MOV     E,L
        MOV     A,B
        STAX    D
        INR     L               ; the next column...
        MOV     A,L
        CPI     COLS+1
        JNZ     CELL
        MVI     L,1             ; ...or the next row
        INR     H
        LDA     ENDPG
        CMP     H
        JNZ     CELL
        RET

; DRAW: show the current grid on the screen, count the live cells, and show the
; status line.
DRAW:   LXI     H,0
        SHLD    POPUL
        LXI     D,SCREEN
        LDA     CURPG
        MOV     H,A
        INR     H
        MVI     C,ROWS
DROW:   MVI     L,1
        MVI     B,COLS
DCELL:  MOV     A,M
        ORA     A
        MVI     A,' '
        JZ      DSHOW
        PUSH    H               ; one more alive
        LHLD    POPUL
        INX     H
        SHLD    POPUL
        POP     H
        MVI     A,ALIVE
DSHOW:  STAX    D
        INX     D
        INR     L
        DCR     B
        JNZ     DCELL
        INR     H
        DCR     C
        JNZ     DROW
        ; the status line: blank it, print it, then turn all of it to inverse video
        LXI     H,STATUS
        MVI     B,COLS
        MVI     A,' '
DBLANK: MOV     M,A
        INX     H
        DCR     B
        JNZ     DBLANK
        LXI     H,24*256+1      ; row 24, column 1
        CALL    SYS_GOTOXY
        LXI     H,T_GEN
        CALL    SYS_PUTS
        LHLD    GENS
        CALL    SYS_PUTDEC
        LXI     H,T_POP
        CALL    SYS_PUTS
        LHLD    POPUL
        CALL    SYS_PUTDEC
        LXI     H,T_KEYS
        CALL    SYS_PUTS        ; (72 characters at most: it never reaches the corner,
DINV:   LXI     H,STATUS        ;  where the screen would scroll)
        MVI     B,COLS
DINVLP: MOV     A,M
        ORI     80H
        MOV     M,A
        INX     H
        DCR     B
        JNZ     DINVLP
        MVI     A,0FFH          ; hide the cursor
        OUT     CURCOL
        RET

; CLEAR: both grids all dead (that makes the borders too).
CLEAR:  MVI     H,GRIDA
        CALL    CLR26
        MVI     H,GRIDB
CLR26:  MVI     L,0             ; 26 pages from page H
        MVI     B,ROWS+2
        XRA     A
CLRLP:  MOV     M,A
        INR     L
        JNZ     CLRLP           ; to the end of the page...
        INR     H               ; ...then the next one
        DCR     B
        JNZ     CLRLP
        RET

; SOUP: a random grid: about a quarter of the cells alive.
SOUP:   LDA     CURPG
        MOV     H,A
        INR     H
        MVI     C,ROWS
SROW:   MVI     L,1
SCELL:  PUSH    H
        CALL    RAND
        CALL    RAND
        CALL    RAND
        CALL    RAND            ; A = 4 new random bits (and more)
        POP     H
        ANI     03H
        MVI     A,0
        JNZ     SSET
        INR     A
SSET:   MOV     M,A
        INR     L
        MOV     A,L
        CPI     COLS+1
        JNZ     SCELL
        INR     H
        DCR     C
        JNZ     SROW
        RET

; RAND: a 16-bit linear feedback shift register (taps B400H), one bit a call.
; A = its low byte. Changes HL.
RAND:   LHLD    SEED
        MOV     A,H
        ORA     A               ; (clears the carry)
        RAR
        MOV     H,A
        MOV     A,L
        RAR
        MOV     L,A             ; the bit shifted out is in the carry
        JNC     RNOX
        MOV     A,H
        XRI     0B4H
        MOV     H,A
RNOX:   SHLD    SEED
        MOV     A,L
        RET

CURPG:  DB      GRIDA
NXTPG:  DB      GRIDB
ENDPG:  DB      0
SEED:   DW      0
GENS:   DW      0
POPUL:  DW      0
T_GEN:  DB      'LIFE  generation ',0
T_POP:  DB      '   population ',0
T_KEYS: DB      '   R: new soup  other keys: quit',0
