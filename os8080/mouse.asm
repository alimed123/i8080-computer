;=====================================================================
; 8080 OS - mouse.asm: the mouse.
;=====================================================================

; MOUSE: where the mouse is: H = row, L = column. A = the buttons held (bit 0 left,
; bit 1 right).
MOUSE:  IN      MOUSEX
        MOV     L,A
        IN      MOUSEY
        MOV     H,A
        IN      MOUSEB
        RET

; CLICK: has the left button been clicked since the last time? NZ: yes, at row H,
; column L (A = 1), and the click is taken. Z: no (A = 0, HL kept).
CLICK:  DI                      ; take all three at once, without a click in between
        LDA     CLICKED
        ORA     A
        JZ      CKNONE
        XRA     A
        STA     CLICKED
        LDA     CLICKY
        MOV     H,A
        LDA     CLICKX
        MOV     L,A
        MVI     A,1
        ORA     A               ; NZ
CKNONE: EI
        RET

; WAITANY: wait for a key (which is taken) or a click. Changes A, HL.
WAITANY: CALL   KEYHIT
        JNZ     GETCHAR         ; a key: take it (GETCHAR returns for us)
        CALL    CLICK
        RNZ                     ; a click
        HLT                     ; nothing yet: sleep until the next interrupt
        JMP     WAITANY
