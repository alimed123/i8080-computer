;=====================================================================
; 8080 OS - screen.asm: the screen. Video memory holds 80 x 25 characters
; (bit 7 = inverse); CURX, CURY are where the next character goes, and the
; screen's cursor registers are kept up to date so it shows there.
;=====================================================================

; PUTCHAR: print the character in A, on the screen and on the console. Keeps all
; registers. With bit 7 set it shows in inverse video (the console gets it without).
PUTCHAR: PUSH   PSW
        PUSH    PSW
        ANI     7FH
        OUT     CONSOLE
        POP     PSW
        CALL    SCRPUT
        POP     PSW
        RET

; SCRPUT: show the character in A on the screen. CR: back to the start of the line.
; LF: down a line (at the bottom, everything scrolls up). BS: one place left.
; Anything else is put at the cursor, which moves on (to the next line at the end
; of one). Keeps BC, DE, HL.
SCRPUT: PUSH    B
        PUSH    D
        PUSH    H
        CPI     CR
        JZ      SPCR
        CPI     LF
        JZ      SPLF
        CPI     BS
        JZ      SPBS
        MOV     B,A             ; B = the character
        CALL    CURADDR         ; HL = where it goes
        MOV     M,B
        LDA     CURX            ; the cursor moves right...
        INR     A
        CPI     COLS
        JC      SPSETX
        CALL    SPDOWN          ; ...or, at the end of the line, to the next one
        XRA     A
SPSETX: STA     CURX
        JMP     SPDONE
SPCR:   XRA     A
        STA     CURX
        JMP     SPDONE
SPLF:   CALL    SPDOWN
        JMP     SPDONE
SPBS:   LDA     CURX
        ORA     A
        JZ      SPDONE
        DCR     A
        STA     CURX
SPDONE: CALL    SHOWCUR
        POP     H
        POP     D
        POP     B
        RET

; SPDOWN: move the cursor down a line; at the bottom, scroll everything up instead.
SPDOWN: LDA     CURY
        INR     A
        CPI     ROWS
        JC      SDSET
        CALL    SCROLL
        MVI     A,ROWS-1
SDSET:  STA     CURY
        RET

; SCROLL: move every line up one, and clear the bottom line. Changes A, BC, DE, HL.
SCROLL: LXI     H,SCREEN+COLS   ; from line 1...
        LXI     D,SCREEN        ; ...to line 0, and so on
        LXI     B,COLS*(ROWS-1)
SCLOOP: MOV     A,M
        STAX    D
        INX     H
        INX     D
        DCX     B
        MOV     A,B
        ORA     C
        JNZ     SCLOOP
        XCHG                    ; HL = the bottom line: clear it
        MVI     B,COLS
SCCLR:  MVI     M,' '
        INX     H
        DCR     B
        JNZ     SCCLR
        RET

; CURADDR: HL = the cursor's place in video memory. Changes A, DE.
CURADDR: LDA    CURY
        CALL    ROWSTART
        LDA     CURX
        MOV     E,A
        MVI     D,0
        DAD     D
        RET

; ROWSTART: HL = where row A (0-24) starts in video memory. Changes A, DE.
ROWSTART: ADD   A               ; two bytes per row in ROWADDR
        MOV     E,A
        MVI     D,0
        LXI     H,ROWADDR
        DAD     D
        MOV     E,M
        INX     H
        MOV     D,M
        XCHG
        RET

ROWADDR: DW     SCREEN+0*COLS,  SCREEN+1*COLS,  SCREEN+2*COLS,  SCREEN+3*COLS
        DW      SCREEN+4*COLS,  SCREEN+5*COLS,  SCREEN+6*COLS,  SCREEN+7*COLS
        DW      SCREEN+8*COLS,  SCREEN+9*COLS,  SCREEN+10*COLS, SCREEN+11*COLS
        DW      SCREEN+12*COLS, SCREEN+13*COLS, SCREEN+14*COLS, SCREEN+15*COLS
        DW      SCREEN+16*COLS, SCREEN+17*COLS, SCREEN+18*COLS, SCREEN+19*COLS
        DW      SCREEN+20*COLS, SCREEN+21*COLS, SCREEN+22*COLS, SCREEN+23*COLS
        DW      SCREEN+24*COLS

; SHOWCUR: tell the screen where the cursor is. Changes A.
SHOWCUR: LDA    CURX
        OUT     CURCOL
        LDA     CURY
        OUT     CURROW
        RET

; CLS: clear the screen; the cursor goes to the top left. Keeps all registers.
CLS:    PUSH    PSW
        PUSH    B
        PUSH    H
        LXI     H,SCREEN
        LXI     B,COLS*ROWS
CLSLP:  MVI     M,' '
        INX     H
        DCX     B
        MOV     A,B
        ORA     C
        JNZ     CLSLP
        XRA     A
        STA     CURX
        STA     CURY
        CALL    SHOWCUR
        POP     H
        POP     B
        POP     PSW
        RET

; GOTOXY: put the cursor at row H, column L (kept on the screen). Keeps all registers.
GOTOXY: PUSH    PSW
        MOV     A,L
        CPI     COLS
        JC      GXCOL
        MVI     A,COLS-1
GXCOL:  STA     CURX
        MOV     A,H
        CPI     ROWS
        JC      GXROW
        MVI     A,ROWS-1
GXROW:  STA     CURY
        CALL    SHOWCUR
        POP     PSW
        RET

; INVROW: turn row A (0-24) into inverse video, or back again. Changes A, B, DE, HL.
INVROW: CALL    ROWSTART
        MVI     B,COLS
IRLOOP: MOV     A,M
        XRI     INVERSE
        MOV     M,A
        INX     H
        DCR     B
        JNZ     IRLOOP
        RET

; PUTSINV: print the text at HL in inverse video. Keeps HL.
PUTSINV: PUSH   H
PILOOP: MOV     A,M
        ORA     A
        JZ      PIEND
        ORI     INVERSE
        CALL    PUTCHAR
        INX     H
        JMP     PILOOP
PIEND:  POP     H
        RET

; FRESHLINE: start a new line, unless the cursor is already at the start of one.
FRESHLINE: LDA  CURX
        ORA     A
        RZ
        JMP     NEWLINE
