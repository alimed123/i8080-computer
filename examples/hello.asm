; HELLO - print a message on the console, one character per second, then stop.
;
;   python -m cpu8080.computer examples/hello.asm     run it in the terminal
;   python -m gui8080 examples/hello.asm              run it in the window
;   python -m asm8080 examples/hello.asm -l           see the listing
;
; The delay counts T-states, so "1 second" means 1 second on a real 2 MHz 8080.
; The simulator is slower than a real 8080, so here each character takes a few seconds.

CONSOLE EQU     01H             ; console data port: OUT prints a character

        ORG     0000H           ; the 8080 starts here after reset

START:  LXI     SP,0000H        ; stack at the top of memory (the first PUSH goes to FFFFH)
        LXI     H,MESSAGE       ; HL points to the text

LOOP:   MOV     A,M             ; get the next character
        ORA     A               ; is it the 0 at the end?
        JZ      DONE
        OUT     CONSOLE         ; print it
        INX     H               ; move to the next character
        CALL    DELAY_1S        ; wait 1 second before the next one
        JMP     LOOP

DONE:   HLT

; --- Subroutines ---

; DELAY_1S: wait 1 second on a 2 MHz 8080, that is 2,000,000 T-states. Changes A, B, DE.
;
; On the 8080 a conditional jump takes 10 T-states whether it jumps or not.
; (On the Z80 it is 7 when it does not jump.)
;
;   inner loop:  DCX 5 + MOV 5 + ORA 4 + JNZ 10           =        24, done 8333 times
;   outer loop:  LXI 10 + 8333 x 24 + DCR 5 + JNZ 10      =   200,017, done 10 times
;   in total:    CALL 17 + MVI 7 + 10 x 200,017 + RET 10  = 2,000,204 T-states = 1.0001 s
DELAY_1S:
        MVI     B,01            ; outer loop: 10 times 0.1 second
OUTER_LOOP:
        LXI     D,8333          ; inner loop: 8333 times 24 T-states = 0.1 second
INNER_LOOP:
        DCX     D               ; 5 T-states   (DCX does not set the flags...)
        MOV     A,E             ; 5
        ORA     D               ; 4            (...so test DE for 0 by hand)
        JNZ     INNER_LOOP      ; 10
        DCR     B               ; 5
        JNZ     OUTER_LOOP      ; 10
        RET                     ; 10

MESSAGE:
        DB      'HELLO, YOKO!',0
