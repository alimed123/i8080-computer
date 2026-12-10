; GUESS - a number guessing game:   GUESS
; The computer thinks of a number from 1 to 100 (from the hundredths of a second on its
; clock when you start); you type guesses and Enter, and it says "too low" or "too high".
; Backspace corrects a typo, and Q quits. Any number can be found in at most 7 guesses
; by halving the range each time.

SYS_PUTCHAR EQU 0040H           ; print the character in A
SYS_PUTS    EQU 0043H           ; print the text at HL, up to a 0 byte
SYS_PUTDEC  EQU 0046H           ; print HL as a decimal number
SYS_NEWLINE EQU 0049H           ; move to the start of the next line
SYS_GETCHAR EQU 004CH           ; wait for a key; it comes back in A
SYS_UPTIME  EQU 0055H           ; HL = seconds since power-on, A = hundredths
MAXDIGITS   EQU 3               ; guesses are typed with at most 3 digits
BACKSPACE   EQU 08H
ENTER       EQU 0DH

        ORG     2100H           ; RUN loads programs here
        LXI     H,INTRO
        CALL    SYS_PUTS
        CALL    SYS_NEWLINE
        CALL    SYS_UPTIME      ; the hundredths, 0 to 99, make the number: 1 to 100
        INR     A
        STA     SECRET
        XRA     A
        STA     TRIES

ASK:    LXI     H,PROMPT
        CALL    SYS_PUTS
        CALL    GETNUM          ; HL = the guess; C: Q, quit
        JC      GIVEUP
        MOV     A,H             ; it must be 1 to 100
        ORA     A
        JNZ     RANGE
        MOV     A,L
        ORA     A
        JZ      RANGE
        CPI     101
        JNC     RANGE
        LXI     H,TRIES         ; count it
        INR     M
        LXI     H,SECRET
        CMP     M               ; guess - number
        JZ      WIN
        LXI     H,TOOLOW
        JC      TELL            ; the guess was below it
        LXI     H,TOOHIGH
TELL:   CALL    SYS_PUTS
        CALL    SYS_NEWLINE
        JMP     ASK

RANGE:  LXI     H,RANGETEXT
        CALL    SYS_PUTS
        CALL    SYS_NEWLINE
        JMP     ASK

WIN:    LXI     H,WINTEXT1
        CALL    SYS_PUTS
        LDA     TRIES
        MOV     L,A
        MVI     H,0
        CALL    SYS_PUTDEC
        LXI     H,WINTEXT2
        CALL    SYS_PUTS
        CALL    SYS_NEWLINE
        RET                     ; back to the shell

GIVEUP: LXI     H,GIVEUPTEXT
        CALL    SYS_PUTS
        LDA     SECRET
        MOV     L,A
        MVI     H,0
        CALL    SYS_PUTDEC
        MVI     A,'.'
        CALL    SYS_PUTCHAR
        CALL    SYS_NEWLINE
        RET

; GETNUM: read a number typed as up to MAXDIGITS digits and Enter, echoing the digits.
; Backspace removes the last one. Returns HL = the number (0 if none was typed), or C
; if Q was typed before any digit.
GETNUM: XRA     A
        STA     NDIGITS
GNKEY:  CALL    SYS_GETCHAR
        CPI     ENTER
        JZ      GNDONE
        CPI     BACKSPACE
        JZ      GNBACK
        CPI     7FH             ; (Delete does the same)
        JZ      GNBACK
        MOV     B,A
        LDA     NDIGITS
        ORA     A
        MOV     A,B
        JNZ     GNDIGIT         ; Q only counts as the first key
        CPI     'Q'
        JZ      GNQUIT
        CPI     'q'
        JZ      GNQUIT
GNDIGIT: SUI    '0'
        JC      GNKEY           ; not a digit
        CPI     10
        JNC     GNKEY
        MOV     B,A             ; B = the digit's value
        LDA     NDIGITS
        CPI     MAXDIGITS
        JNC     GNKEY           ; no room for another
        MOV     E,A
        MVI     D,0
        LXI     H,DIGITS
        DAD     D
        MOV     M,B             ; DIGITS[NDIGITS] = the digit
        INR     A
        STA     NDIGITS
        MOV     A,B
        ADI     '0'
        CALL    SYS_PUTCHAR
        JMP     GNKEY

GNBACK: LDA     NDIGITS
        ORA     A
        JZ      GNKEY           ; nothing to remove
        DCR     A
        STA     NDIGITS
        MVI     A,BACKSPACE     ; move back, blank the digit, and move back again
        CALL    SYS_PUTCHAR
        MVI     A,' '
        CALL    SYS_PUTCHAR
        MVI     A,BACKSPACE
        CALL    SYS_PUTCHAR
        JMP     GNKEY

GNQUIT: CALL    SYS_NEWLINE
        STC
        RET

GNDONE: CALL    SYS_NEWLINE
        LXI     H,0             ; HL = HL * 10 + digit, for each digit
        LXI     D,DIGITS
        LDA     NDIGITS
        MOV     C,A
        ORA     A
        RZ                      ; none: 0 (and C is clear)
GNCONV: PUSH    D
        MOV     D,H
        MOV     E,L
        DAD     H               ; * 2
        DAD     H               ; * 4
        DAD     D               ; * 5
        DAD     H               ; * 10
        POP     D
        LDAX    D
        PUSH    D
        MVI     D,0
        MOV     E,A
        DAD     D
        POP     D
        INX     D
        DCR     C
        JNZ     GNCONV
        ORA     A               ; (clear C)
        RET

SECRET: DB      0               ; the number to find
TRIES:  DB      0               ; guesses so far
NDIGITS: DB     0               ; digits typed so far
DIGITS: DB      0,0,0
INTRO:  DB      'I am thinking of a number from 1 to 100. Can you guess it?',0
PROMPT: DB      'Your guess (Q quits)? ',0
TOOLOW: DB      'Too low.',0
TOOHIGH: DB      'Too high.',0
RANGETEXT: DB   'Please type a number from 1 to 100.',0
WINTEXT1: DB    'Yes! You got it in ',0
WINTEXT2: DB    ' guesses.',0
GIVEUPTEXT: DB  'The number was ',0
