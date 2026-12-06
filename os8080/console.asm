;=====================================================================
; 8080 OS - console.asm: keys, the clock, and printing text and numbers.
; Most of the system calls (in boot.asm) jump here.
;=====================================================================

; GETCHAR: wait for a key and return it in A.
; Keys are put in KEYBUF by the keyboard interrupt (KEY_INT). While there are none, the
; CPU sleeps in HLT until the next interrupt, instead of asking the keyboard again and again.
GETCHAR: PUSH   H
GCWAIT: DI                      ; look at the buffer without being interrupted
        LDA     KEYHEAD
        LXI     H,KEYTAIL
        CMP     M
        JNZ     GCTAKE          ; a key is waiting
        EI                      ; EI only takes effect after the next instruction, so no
        HLT                     ; interrupt can slip in between: HLT is sure to see it
        JMP     GCWAIT
GCTAKE: PUSH    B
        MOV     B,A             ; B = where the key is
        ADI     LOW KEYBUF
        MOV     L,A
        MVI     H,HIGH KEYBUF
        MOV     C,M             ; C = the key
        MOV     A,B             ; the next place to take from
        INR     A
        ANI     KEYMASK
        STA     KEYHEAD
        MVI     A,INT_ALL       ; there is room now: listen to the keyboard again
        OUT     INTMASK         ; (KEY_INT stops listening when KEYBUF is full)
        MOV     A,C
        POP     B
        POP     H
        EI
        RET

; KEYHIT: A = how many keys are waiting (0 means none, and then Z is set).
KEYHIT: PUSH    H
        LXI     H,KEYHEAD
        LDA     KEYTAIL
        SUB     M
        ANI     KEYMASK
        POP     H
        RET

; UPTIME: HL = whole seconds since power-on, A = hundredths of a second (0-99).
UPTIME: DI                      ; read both parts without a timer tick in between
        LHLD    SECONDS
        LDA     HUNDRTH
        EI
        RET

; NEWLINE: move to the start of the next line.
NEWLINE: MVI    A,CR
        CALL    PUTCHAR
        MVI     A,LF
        JMP     PUTCHAR         ; PUTCHAR returns for us

; PUTS: print the text at HL, up to a 0 byte.
PUTS:   PUSH    H
PUTSLP: MOV     A,M
        ORA     A               ; the 0 at the end?
        JZ      PUTSEND
        CALL    PUTCHAR
        INX     H
        JMP     PUTSLP
PUTSEND: POP    H
        RET

; PUTSNL: print the text at HL, then a new line.
PUTSNL: CALL    PUTS
        JMP     NEWLINE

; PUTHEX: print A as two hex digits. Keeps A.
PUTHEX: PUSH    PSW
        RRC                     ; the high digit first
        RRC
        RRC
        RRC
        CALL    HEXOUT
        POP     PSW
        PUSH    PSW
        CALL    HEXOUT          ; then the low digit
        POP     PSW
        RET
HEXOUT: ANI     0FH             ; print the low 4 bits of A as 0-9 or A-F
        ADI     '0'
        CPI     '9'+1
        JC      PUTCHAR
        ADI     'A'-'9'-1
        JMP     PUTCHAR

; PUTDEC: print HL as an unsigned decimal number (0 to 65535), no leading zeros.
; The 8080 cannot divide, so each digit is found by counting how many times
; 10000, 1000, 100 and 10 can be subtracted.
PUTDEC: PUSH    B
        PUSH    D
        PUSH    H
        MVI     B,0             ; B = 1 once a digit has been printed
        LXI     D,10000
        CALL    DIGIT
        LXI     D,1000
        CALL    DIGIT
        LXI     D,100
        CALL    DIGIT
        LXI     D,10
        CALL    DIGIT
        MOV     A,L             ; what is left (0-9) is the last digit,
        ADI     '0'             ; which is always printed, even if it is 0
        CALL    PUTCHAR
        POP     H
        POP     D
        POP     B
        RET

; DIGIT: print how many times DE fits into HL; leave the rest in HL.
; B says whether a digit was printed before (so leading zeros are skipped).
DIGIT:  MVI     C,'0'           ; C = the digit, as a character
DIGLP:  MOV     A,L             ; HL = HL - DE
        SUB     E
        MOV     L,A
        MOV     A,H
        SBB     D
        MOV     H,A
        JC      DIGEND          ; below zero: DE does not fit any more
        INR     C
        JMP     DIGLP
DIGEND: DAD     D               ; undo the last subtraction
        MOV     A,C
        CPI     '0'
        JNZ     DIGOUT          ; not a zero: print it
        MOV     A,B
        ORA     A
        RZ                      ; a zero before any other digit: skip it
DIGOUT: MVI     B,1
        MOV     A,C
        JMP     PUTCHAR         ; PUTCHAR returns for us

; PUT2DEC: print A (0-99) as two decimal digits, 07 for 7. Changes A.
PUT2DEC: PUSH   B
        MVI     B,'0'-1         ; B = the tens digit, as a character
P2TENS: INR     B
        SUI     10
        JNC     P2TENS
        ADI     10+'0'          ; what is left is the ones digit
        MOV     C,A
        MOV     A,B
        CALL    PUTCHAR
        MOV     A,C
        CALL    PUTCHAR
        POP     B
        RET
