;=====================================================================
; 8080 OS - cmdline.asm: reading the command line, and taking words and
; numbers from it.
;=====================================================================

; GETLINE: read a line from the keyboard into LINE, ending it with a 0.
; Shows what is typed; Backspace deletes; lower case is stored as upper case.
; Changes A, BC, HL.
GETLINE: LXI    H,LINE
        MVI     B,0             ; B = characters so far
GLLOOP: CALL    GETCHAR
        CPI     CR
        JZ      GLEND
        CPI     LF
        JZ      GLEND
        CPI     BS
        JZ      GLBACK
        CPI     DEL
        JZ      GLBACK
        JNC     GLLOOP          ; above 7FH: ignore
        CPI     ' '
        JC      GLLOOP          ; other control characters: ignore
        MOV     C,A
        MOV     A,B
        CPI     LINEMAX
        JNC     GLLOOP          ; the line is full: ignore
        MOV     A,C
        CALL    PUTCHAR         ; show it
        CALL    UPCASE
        MOV     M,A
        INX     H
        INR     B
        JMP     GLLOOP
GLBACK: MOV     A,B
        ORA     A
        JZ      GLLOOP          ; nothing to delete
        DCX     H
        DCR     B
        MVI     A,BS            ; back, space, back: rub it out on the screen
        CALL    PUTCHAR
        MVI     A,' '
        CALL    PUTCHAR
        MVI     A,BS
        CALL    PUTCHAR
        JMP     GLLOOP
GLEND:  MVI     M,0
        JMP     NEWLINE

; UPCASE: a lower case letter in A becomes upper case; anything else stays. Changes A.
UPCASE: CPI     'a'
        RC
        CPI     'z'+1
        RNC
        SUI     'a'-'A'
        RET

; SKIPSP: move DE past any spaces. Changes A.
SKIPSP: LDAX    D
        CPI     ' '
        RNZ
        INX     D
        JMP     SKIPSP

; ENDARGS: check that only spaces are left at DE.
; If something else is, say so and return CY. Changes A (and HL if it complains).
ENDARGS: CALL   SKIPSP
        LDAX    D
        ORA     A
        RZ                      ; nothing left (ORA cleared CY)
        LXI     H,EXTRA_MSG
        CALL    PUTSNL
        STC
        RET

; GETHEX: read a hex number at DE into HL; DE moves past it.
; CY if there is no hex number there, or it is bigger than FFFFH. Changes A.
GETHEX: CALL    SKIPSP
        LXI     H,0
        CALL    HEXDIG
        RC                      ; not a hex digit: no number here
GHLOOP: DAD     H               ; HL = HL * 16 + digit
        RC
        DAD     H
        RC
        DAD     H
        RC
        DAD     H
        RC
        ORA     L
        MOV     L,A
        INX     D
        CALL    HEXDIG
        JNC     GHLOOP
        ORA     A               ; the number has ended: clear CY
        RET

; HEXDIG: A = the value (0-15) of the hex digit at DE, with NC.
; CY if the character there is not 0-9 or A-F. Does not move DE.
HEXDIG: LDAX    D
        SUI     '0'
        RC                      ; below '0'
        CPI     10
        CMC
        RNC                     ; '0'-'9'
        SUI     'A'-'0'
        RC                      ; between '9' and 'A'
        CPI     6
        CMC
        RC                      ; after 'F'
        ADI     10              ; 'A'-'F' -> 10-15
        RET

; GETDEC: read a decimal number at DE into HL; DE moves past it.
; CY if there is no number there, or it is bigger than 65535. Changes A, BC.
GETDEC: CALL    SKIPSP
        LXI     H,0
        LDAX    D
        SUI     '0'
        CPI     10
        CMC
        RC                      ; not a digit: no number here
GDLOOP: LDAX    D
        SUI     '0'
        CPI     10
        RNC                     ; not a digit: the number has ended (NC)
        MOV     B,H             ; HL = HL * 10 + digit
        MOV     C,L
        DAD     H               ; x2
        RC
        DAD     H               ; x4
        RC
        DAD     B               ; x5
        RC
        DAD     H               ; x10
        RC
        MOV     C,A
        MVI     B,0
        DAD     B
        RC
        INX     D
        JMP     GDLOOP

; Messages
EXTRA_MSG:  DB  'Too much after the command',0
