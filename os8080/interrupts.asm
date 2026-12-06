;=====================================================================
; 8080 OS - interrupts.asm: the interrupt routines. The CPU turns
; interrupts off when it takes one, so each routine ends with EI, then RET
; (EI waits for the RET to finish). They save every register they use:
; the interrupted program must not notice.
;=====================================================================

; TIMER_INT: 100 times a second (RST 1). Counts the clock forward.
TIMER_INT: PUSH PSW
        LDA     HUNDRTH
        INR     A
        CPI     100
        JC      TISAVE          ; still within the same second
        PUSH    H               ; a whole second more
        LHLD    SECONDS
        INX     H
        SHLD    SECONDS
        POP     H
        XRA     A
TISAVE: STA     HUNDRTH
        POP     PSW
        EI
        RET

; KEY_INT: a key is waiting (RST 2). Take it into KEYBUF.
; If KEYBUF is full, leave the key in the keyboard and stop listening to the keyboard
; until GETCHAR has made room: so no key is ever lost, however fast they come.
KEY_INT: PUSH   PSW
        PUSH    B
        PUSH    H
        LDA     KEYTAIL
        MOV     C,A             ; C = where the key goes
        INR     A
        ANI     KEYMASK
        MOV     B,A             ; B = the place after that
        LXI     H,KEYHEAD
        CMP     M
        JZ      KIFULL          ; no room
        MOV     A,C
        ADI     LOW KEYBUF
        MOV     L,A
        MVI     H,HIGH KEYBUF
        IN      CONSOLE         ; take the key...
        MOV     M,A             ; ...store it...
        MOV     A,B
        STA     KEYTAIL         ; ...and only then show that it is there
        JMP     KIDONE
KIFULL: MVI     A,INT_NOKEY     ; no room: stop listening to the keyboard for now
        OUT     INTMASK
KIDONE: POP     H
        POP     B
        POP     PSW
        EI
        RET

; MOUSE_INT: a mouse button was pressed or let go (RST 3). Remember a left click.
MOUSE_INT: PUSH PSW
        IN      PRESSES         ; pressed since we last looked (looking clears it)
        ANI     01H             ; the left button?
        JZ      MIDONE
        IN      MOUSEX          ; where the mouse is
        STA     CLICKX
        IN      MOUSEY
        STA     CLICKY
        MVI     A,1
        STA     CLICKED
MIDONE: POP     PSW
        EI
        RET
