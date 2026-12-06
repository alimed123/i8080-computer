; ECHO - print what comes after its name:   ECHO HELLO THERE
; A program starts with DE pointing to its arguments: the rest of the
; command line, ending with a 0 byte.

SYS_PUTS EQU    0043H           ; print the text at HL, up to a 0 byte

        ORG     2100H           ; RUN loads programs here
        XCHG                    ; HL = the arguments
        CALL    SYS_PUTS
        RET                     ; back to the shell
