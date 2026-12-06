; CLOCK - show the time since power-on, once a second, until a key is pressed.
; It uses the system calls that came with interrupts: UPTIME and KEYHIT.
; Between checks it sleeps in HLT: the timer wakes it 100 times a second.

SYS_PUTCHAR EQU 0040H           ; print the character in A
SYS_PUTS    EQU 0043H           ; print the text at HL
SYS_PUTDEC  EQU 0046H           ; print HL as a decimal number
SYS_GETCHAR EQU 004CH           ; wait for a key; it comes back in A
SYS_KEYHIT  EQU 0052H           ; A = keys waiting (Z if none)
SYS_UPTIME  EQU 0055H           ; HL = seconds since power-on, A = hundredths
CR          EQU 0DH

        ORG     2100H           ; RUN loads programs here
LOOP:   CALL    SYS_KEYHIT
        JNZ     DONE            ; a key: stop
        CALL    SYS_UPTIME      ; HL = seconds
        LDA     SHOWN
        CMP     L
        JZ      SLEEP           ; still the second we showed last
        MOV     A,L
        STA     SHOWN
        MVI     A,CR            ; back to the start of the line...
        CALL    SYS_PUTCHAR
        CALL    SYS_PUTDEC      ; ...and show the new time over the old one
        LXI     H,TEXT
        CALL    SYS_PUTS
SLEEP:  HLT                     ; until the next interrupt: a timer tick or a key
        JMP     LOOP
DONE:   CALL    SYS_GETCHAR     ; take the key that stopped us
        RET                     ; back to the shell

SHOWN:  DB      0FFH            ; the second shown last (its low byte)
TEXT:   DB      ' seconds since power-on. Press a key to stop.',0
