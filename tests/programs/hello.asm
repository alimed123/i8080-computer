; Test program: print a message, then halt. Quick (about 600 T-states).
; The tests rely on this exact program; examples/hello.asm is the one to experiment with.

CONSOLE EQU     01H             ; console data port: OUT prints a character

        ORG     0000H

START:  LXI     SP,0000H
        LXI     H,MESSAGE
LOOP:   MOV     A,M
        ORA     A
        JZ      DONE
        OUT     CONSOLE
        INX     H
        JMP     LOOP
DONE:   HLT

MESSAGE:
        DB      'HELLO, 8080!',0
