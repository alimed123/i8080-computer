; PRIMES - the sieve of Eratosthenes:   PRIMES        the primes up to 1000
;                                       PRIMES 5000   the primes up to 5000
; Every number from 2 to N gets a byte at SIEVE (1 = maybe prime). For each prime p,
; starting from p*p, every p-th byte is crossed out. What is left is printed in
; columns, then how many there are.

SYS_PUTCHAR EQU 0040H           ; print the character in A
SYS_PUTS    EQU 0043H           ; print the text at HL, up to a 0 byte
SYS_PUTDEC  EQU 0046H           ; print HL as a decimal number
SYS_NEWLINE EQU 0049H           ; move to the start of the next line
SIEVE       EQU 3000H           ; one byte per number, 0 to N
NMAX        EQU 30000           ; the most that fits below video memory (E000H)
WIDTH       EQU 6               ; each number takes 6 places on the screen...
PERLINE     EQU 13              ; ...and 13 of them fill a line

        ORG     2100H           ; RUN loads programs here
        XCHG                    ; HL = the arguments
        CALL    READNUM         ; DE = N (1000 if none given); C if not a number
        JC      USAGE
        LXI     H,-2            ; N must be 2 to NMAX
        DAD     D
        JNC     USAGE           ; N < 2
        LXI     H,-(NMAX+1)
        DAD     D
        JC      USAGE           ; N > NMAX
        XCHG
        SHLD    N

; Fill SIEVE[0..N] with 1s, then cross out 0 and 1.
        LHLD    N
        INX     H               ; N+1 bytes
        MOV     B,H
        MOV     C,L
        LXI     H,SIEVE
FILL:   MVI     M,1
        INX     H
        DCX     B
        MOV     A,B
        ORA     C
        JNZ     FILL
        XRA     A
        STA     SIEVE
        STA     SIEVE+1

; For p = 2, 3, ... while p*p <= N: if p is still in, cross out p*p, p*p+p, ...
        LXI     H,2
        SHLD    P
        LXI     H,4
        SHLD    SQUARE
NEXTP:  LHLD    SQUARE          ; done when p*p > N
        XCHG
        LHLD    N
        CALL    CMPHD           ; C: N < p*p
        JC      SHOW
        LHLD    P
        LXI     D,SIEVE
        DAD     D
        MOV     A,M
        ORA     A
        JZ      NOTP            ; p was crossed out: not a prime
        LHLD    P               ; DE = p (the step)
        XCHG
        LHLD    SQUARE          ; HL = the multiple, starting at p*p
CROSS:  PUSH    H
        LXI     B,SIEVE
        DAD     B
        MVI     M,0             ; cross it out
        POP     H
        DAD     D               ; the next multiple
        JC      NOTP            ; (past FFFFH: far past N)
        PUSH    D
        XCHG
        LHLD    N
        CALL    CMPHD           ; C: N < the multiple
        XCHG
        POP     D
        JNC     CROSS
NOTP:   LHLD    P               ; (p+1)^2 = p^2 + 2p + 1
        MOV     D,H
        MOV     E,L
        DAD     H
        INX     H
        XCHG                    ; DE = 2p + 1, HL = p
        INX     H
        SHLD    P
        LHLD    SQUARE
        DAD     D
        SHLD    SQUARE
        JMP     NEXTP

; Print what is left, PERLINE to a line, and count it.
SHOW:   LXI     H,0
        SHLD    COUNT
        MVI     A,PERLINE
        STA     ONLINE
        LXI     H,2             ; HL = the number
SHOWLP: PUSH    H
        LXI     D,SIEVE
        DAD     D
        MOV     A,M
        POP     H
        ORA     A
        JZ      SHOWNX          ; crossed out
        CALL    PUTNUM
        PUSH    H
        LHLD    COUNT
        INX     H
        SHLD    COUNT
        POP     H
        LDA     ONLINE
        DCR     A
        JNZ     SAMELN
        CALL    SYS_NEWLINE
        MVI     A,PERLINE
SAMELN: STA     ONLINE
SHOWNX: XCHG                    ; next, unless it was N
        LHLD    N
        CALL    CMPHD           ; Z: it was N
        XCHG
        JZ      TOTAL
        INX     H
        JMP     SHOWLP

TOTAL:  LDA     ONLINE
        CPI     PERLINE
        CNZ     SYS_NEWLINE     ; finish the last line
        CALL    SYS_NEWLINE
        LHLD    COUNT
        CALL    SYS_PUTDEC
        LXI     H,TEXT1
        CALL    SYS_PUTS
        LHLD    N
        CALL    SYS_PUTDEC
        LXI     H,TEXT2
        CALL    SYS_PUTS
        CALL    SYS_NEWLINE
        RET                     ; back to the shell

USAGE:  LXI     H,HELP
        CALL    SYS_PUTS
        CALL    SYS_NEWLINE
        RET

; PUTNUM: print HL right-aligned in WIDTH places. Keeps HL.
PUTNUM: PUSH    H
        MVI     B,WIDTH-1       ; B = spaces to print: WIDTH minus the digits
        LXI     D,-10
        CALL    FEWER
        LXI     D,-100
        CALL    FEWER
        LXI     D,-1000
        CALL    FEWER
        LXI     D,-10000
        CALL    FEWER
PAD:    MVI     A,' '
        CALL    SYS_PUTCHAR
        DCR     B
        JNZ     PAD
        POP     H
        PUSH    H
        CALL    SYS_PUTDEC
        POP     H
        RET
FEWER:  PUSH    H               ; one space fewer if HL >= -DE
        DAD     D
        POP     H
        RNC
        DCR     B
        RET

; CMPHD: compare HL with DE (unsigned). C: HL < DE; Z: HL = DE.
CMPHD:  MOV     A,H
        CMP     D
        RNZ
        MOV     A,L
        CMP     E
        RET

; READNUM: read a decimal number at HL into DE (1000 if there is none).
; C: not a number, or more than 65535.
READNUM: MOV    A,M             ; skip spaces
        CPI     ' '
        JNZ     RNSTART
        INX     H
        JMP     READNUM
RNSTART: LXI    D,1000
        ORA     A
        RZ                      ; nothing given (and C is clear after ORA)
        LXI     D,0
RNLOOP: MOV     A,M
        ORA     A
        RZ                      ; the end: done
        CPI     ' '
        RZ
        SUI     '0'
        RC                      ; below '0'
        CPI     10
        CMC
        RC                      ; above '9'
        PUSH    H
        MOV     H,D             ; DE = DE * 10 + the digit
        MOV     L,E
        DAD     H               ; * 2
        JC      RNBIG
        DAD     H               ; * 4
        JC      RNBIG
        DAD     D               ; * 5
        JC      RNBIG
        DAD     H               ; * 10
        JC      RNBIG
        MOV     E,A
        MVI     D,0
        DAD     D
        JC      RNBIG
        XCHG
        POP     H
        INX     H
        JMP     RNLOOP
RNBIG:  POP     H
        STC
        RET

N:      DW      0
P:      DW      0
SQUARE: DW      0
COUNT:  DW      0
ONLINE: DB      0
TEXT1:  DB      ' primes up to ',0
TEXT2:  DB      '. The sieve of Eratosthenes, in 8080 assembly.',0
HELP:   DB      'PRIMES n: the primes from 2 to n (2 to 30000; 1000 if no n)',0
