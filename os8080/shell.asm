;=====================================================================
; 8080 OS - shell.asm: the shell. It prompts, reads a line, finds the
; command, runs it, and repeats. Also the commands that need no disk.
;=====================================================================

SHELL:  LXI     SP,STACK        ; every command starts with a clean stack
        EI                      ; (and with interrupts on, even if a program turned them off)
        XRA     A
        STA     QUIET
        CALL    FRESHLINE       ; if the last command left the cursor mid-line
        LXI     H,PROMPT
        CALL    PUTS
        CALL    GETLINE
        LXI     D,LINE
        CALL    SKIPSP
        LDAX    D
        ORA     A
        JZ      SHELL           ; an empty line: just prompt again
        CALL    FIND            ; HL = the command's routine, DE = after its name
        JC      UNKNOWN
        CALL    CALLHL          ; run the command; it returns here
        JMP     SHELL

CALLHL: PCHL                    ; "CALL (HL)": the CALL above pushed the return address

; Not a built-in command: perhaps it is a program on the disk (NAME.COM).
; Look for it without any messages; if it is not there, it is an unknown command.
UNKNOWN: PUSH   D               ; the start of the word
        MVI     A,1
        STA     QUIET
        CALL    GETNAME         ; a good file name...
        CNC     FINDPROG        ; ...of a program that is on the disk?
        PUSH    PSW
        XRA     A
        STA     QUIET
        POP     PSW
        JC      UNKMSG
        POP     B               ; (forget the start of the word)
        CALL    LOADPROG
        JC      SHELL
        CALL    SKIPSP          ; DE -> its arguments
        CALL    PROGRAM         ; run it; it comes back with RET
        JMP     SHELL
UNKMSG: POP     D
        LXI     H,UNK_MSG       ; "Unknown command: "
        CALL    PUTS
UNKLP:  LDAX    D               ; print the word that was typed
        ORA     A
        JZ      UNKEND
        CPI     ' '
        JZ      UNKEND
        CALL    PUTCHAR
        INX     D
        JMP     UNKLP
UNKEND: LXI     H,UNK2_MSG      ; " (type HELP)"
        CALL    PUTSNL
        JMP     SHELL

; FIND: look up the word at DE in the COMMANDS table.
; Found:     NC, HL = the command's routine, DE = just after the word.
; Not found: CY, DE = still at the start of the word. Changes A, BC.
FIND:   LXI     H,COMMANDS
FNEXT:  MOV     A,M
        ORA     A
        STC
        RZ                      ; the end of the table: not found
        PUSH    D               ; remember where the word starts
FCMP:   MOV     A,M             ; compare the name in the table with the word
        ORA     A
        JZ      FEND            ; the whole name matched...
        LDAX    D
        CMP     M
        JNZ     FDIFF
        INX     H
        INX     D
        JMP     FCMP
FEND:   LDAX    D               ; ...and the word must end here too
        ORA     A
        JZ      FFOUND
        CPI     ' '
        JZ      FFOUND
FDIFF:  POP     D               ; not this one: back to the start of the word
FSKIP:  MOV     A,M             ; skip the rest of the name and its 0
        INX     H
        ORA     A
        JNZ     FSKIP
        INX     H               ; and the routine's address
        INX     H
        JMP     FNEXT
FFOUND: POP     B               ; forget the saved start
        INX     H               ; skip the name's 0
        MOV     A,M             ; HL = the routine's address
        INX     H
        MOV     H,M
        MOV     L,A
        ORA     A               ; NC: found
        RET

; The commands: each is a name, a 0, and the address of its routine.
COMMANDS:
        DB      'HELP',0
        DW      CMD_HELP
        DB      'MEM',0
        DW      CMD_MEM
        DB      'SET',0
        DW      CMD_SET
        DB      'GO',0
        DW      CMD_GO
        DB      'SUM',0
        DW      CMD_SUM
        DB      'DIR',0
        DW      CMD_DIR
        DB      'TYPE',0
        DW      CMD_TYPE
        DB      'LOAD',0
        DW      CMD_LOAD
        DB      'SAVE',0
        DW      CMD_SAVE
        DB      'DEL',0
        DW      CMD_DEL
        DB      'FORMAT',0
        DW      CMD_FORMAT
        DB      'RUN',0
        DW      CMD_RUN
        DB      'UPTIME',0
        DW      CMD_UPTIME
        DB      'FILES',0
        DW      CMD_FILES
        DB      'CLS',0
        DW      CLS
        DB      0               ; the end of the table

;---------------------------------------------------------------------
; Commands. Each one is called with DE pointing just after its name.
;---------------------------------------------------------------------

; HELP
CMD_HELP: LXI   H,HELP_TEXT
        JMP     PUTS

; MEM addr: show 64 bytes of memory, 16 to a line.
CMD_MEM: CALL   GETHEX          ; HL = the address
        JC      BADNUM
        CALL    ENDARGS
        RC
        MVI     C,4             ; C = lines to go
MEMROW: MOV     A,H             ; the address...
        CALL    PUTHEX
        MOV     A,L
        CALL    PUTHEX
        MVI     A,':'
        CALL    PUTCHAR
        MVI     B,16            ; ...then 16 bytes
MEMBYT: MVI     A,' '
        CALL    PUTCHAR
        MOV     A,M
        CALL    PUTHEX
        INX     H
        DCR     B
        JNZ     MEMBYT
        CALL    NEWLINE
        DCR     C
        JNZ     MEMROW
        RET

; SET addr b b ...: write bytes into memory, starting at addr.
CMD_SET: CALL   GETHEX          ; HL = the address
        JC      BADNUM
        MOV     B,H             ; BC = where the next byte goes
        MOV     C,L
SETLP:  CALL    SKIPSP
        LDAX    D
        ORA     A
        JZ      SETEND          ; no more bytes
        CALL    GETHEX          ; HL = the next byte
        JC      BADNUM
        MOV     A,H
        ORA     A
        JNZ     BADBYTE         ; more than FFH
        MOV     A,L
        STAX    B
        INX     B
        JMP     SETLP
SETEND: LXI     H,OK_MSG
        JMP     PUTSNL

; GO addr: run the program at addr. Its RET goes back to the shell.
CMD_GO: CALL    GETHEX          ; HL = the address
        JC      BADNUM
        CALL    ENDARGS
        RC
        PCHL                    ; the shell's CALL left the return address on the stack

; SUM n: add up the numbers 1 to n (n is decimal).
CMD_SUM: CALL   GETDEC          ; HL = n
        JC      BADSUM
        CALL    ENDARGS
        RC
        MOV     A,H             ; n must be at least 1...
        ORA     L
        JZ      BADSUM
        MOV     A,L             ; ...and at most SUMMAX
        SUI     LOW (SUMMAX+1)
        MOV     A,H
        SBI     HIGH (SUMMAX+1)
        JNC     BADSUM
        PUSH    H
        LXI     H,SUM_MSG       ; "Sum of 1 to "
        CALL    PUTS
        POP     H
        CALL    PUTDEC
        PUSH    H
        LXI     H,SUM2_MSG      ; " = "
        CALL    PUTS
        POP     H
        CALL    SUM
        CALL    PUTDEC
        JMP     NEWLINE

; SUM: HL = 1 + 2 + ... + n, for n = HL (1 to SUMMAX). Changes A, DE.
SUM:    XCHG                    ; DE = the next number to add
        LXI     H,0             ; HL = the total so far
SUMLP:  DAD     D
        DCX     D
        MOV     A,D
        ORA     E
        JNZ     SUMLP           ; until the number reaches 0
        RET

; Error messages for the commands
BADNUM: LXI     H,NUM_MSG
        JMP     PUTSNL
BADBYTE: LXI    H,BYTE_MSG
        JMP     PUTSNL
BADSUM: LXI     H,SUMR_MSG
        JMP     PUTSNL

; UPTIME: how long since power-on, from the clock the timer interrupt keeps.
CMD_UPTIME: CALL ENDARGS
        RC
        LXI     H,UP_MSG        ; "Up for "
        CALL    PUTS
        CALL    UPTIME          ; HL = seconds, A = hundredths
        PUSH    PSW             ; (PUTDEC may change A: keep the hundredths safe)
        CALL    PUTDEC
        MVI     A,'.'
        CALL    PUTCHAR
        POP     PSW
        CALL    PUT2DEC
        LXI     H,SECS_MSG      ; " seconds"
        JMP     PUTSNL

; Messages
PROMPT:     DB  '> ',0
HELP_TEXT:  DB  'Commands (numbers are hex, except for SUM):',CR,LF
            DB  '  HELP              this list',CR,LF
            DB  '  MEM addr          show 64 bytes of memory',CR,LF
            DB  '  SET addr b b ..   write bytes into memory',CR,LF
            DB  '  GO addr           run the program at addr (it ends with RET)',CR,LF
            DB  '  SUM n             add up 1 to n (n is decimal, 1 to 361)',CR,LF
            DB  '  UPTIME            time since power-on',CR,LF
            DB  '  CLS               clear the screen',CR,LF
            DB  'Files (names like HELLO or HELLO.TXT):',CR,LF
            DB  '  DIR               list the files on the disk',CR,LF
            DB  '  TYPE name         show a text file',CR,LF
            DB  '  LOAD name addr    copy a file into memory at addr',CR,LF
            DB  '  SAVE name addr n  save n bytes of memory from addr as a file',CR,LF
            DB  '  DEL name          delete a file',CR,LF
            DB  '  FORMAT            erase the disk',CR,LF
            DB  '  FILES             the files as icons, to open (in the screen window)',CR,LF
            DB  'Programs:',CR,LF
            DB  '  RUN name args     load name (.COM if no type) at 2100 and run it',CR,LF
            DB  '  name args         the same, for a .COM program on the disk',CR,LF
            DB  '  EDIT name         edit a text file (EDIT.COM, on the disk)',CR,LF,0
UNK_MSG:    DB  'Unknown command: ',0
UNK2_MSG:   DB  ' (type HELP)',0
NUM_MSG:    DB  'Expected a hex number',0
BYTE_MSG:   DB  'A byte must be 00 to FF',0
SUMR_MSG:   DB  'SUM needs a number from 1 to 361',0
OK_MSG:     DB  'OK',0
SUM_MSG:    DB  'Sum of 1 to ',0
SUM2_MSG:   DB  ' = ',0
UP_MSG:     DB  'Up for ',0
SECS_MSG:   DB  ' seconds',0
