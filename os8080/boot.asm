;=====================================================================
; 8080 OS - ROM, version 0.7: boot, a command shell, files on a disk, programs,
;                             interrupts (a 100 Hz clock, a keyboard buffer),
;                             a text screen with a mouse, file calls for
;                             programs, and files as icons
;
; After reset the 8080 starts at 0000H, which is in this ROM. It sets up
; the stack, prints a banner, and then runs the shell: it shows a "> "
; prompt, reads a command line from the keyboard, and runs the command.
; Everything it prints goes to the screen, and to the console as well.
;
; Run it:        python -m gui8080                 (window)
;                python -m cpu8080.computer os8080/boot.asm   (terminal)
; Listing:       python -m asm8080 os8080/boot.asm -l
;
; This file is the start of the ROM: the reset and interrupt vectors, the
; system calls, and BOOT. The rest of the OS is in the files it includes:
;
;   defs.asm        names for the I/O ports, characters, and RAM
;   shell.asm       the shell, and the commands that need no disk
;   filecmds.asm    the file commands, and RUN
;   fm.asm          FILES: the files as icons, to open
;   filecalls.asm   the file system calls, for programs
;   fs.asm          the file system
;   errors.asm      the errors: their numbers and messages
;   disk.asm        the disk driver
;   cmdline.asm     reading the command line: words and numbers
;   console.asm     keys, the clock, printing text and numbers
;   interrupts.asm  the interrupt routines
;   screen.asm      the screen driver
;   mouse.asm       the mouse
;
; Memory map:    0000H-1FFFH  ROM (this file and the files it includes)
;                2000H-20FFH  RAM used by the OS (the command line, variables)
;                2100H-DFFFH  RAM free for programs (RUN loads them at 2100H)
;                E000H-E7CFH  video memory: 80 x 25 characters (bit 7 = inverse)
;                F800H-FCFFH  RAM used by the OS (the directory and a sector buffer)
;                FD00H-FFFFH  the stack
;=====================================================================

        INCLUDE defs.asm

;---------------------------------------------------------------------
; Reset entry, and the interrupt vectors: an interrupt runs RST n, which
; calls address 8 * n. (RST 4-7, 0020H-003FH, are still free.)
;---------------------------------------------------------------------
        ORG     0000H
        JMP     BOOT
        ORG     0008H           ; RST 1: the timer
        JMP     TIMER_INT
        ORG     0010H           ; RST 2: the keyboard
        JMP     KEY_INT
        ORG     0018H           ; RST 3: the mouse
        JMP     MOUSE_INT

;---------------------------------------------------------------------
; System calls, at fixed addresses so programs can always find them,
; even when the routines behind them move. (Like the CP/M BIOS table.)
; New entries are only ever added at the end.
; All of them keep BC, DE and HL (except those that return a result in HL).
; They may change A and the flags.
;---------------------------------------------------------------------
        ORG     0040H
SYS_PUTCHAR:    JMP     PUTCHAR ; 0040H  print the character in A
SYS_PUTS:       JMP     PUTS    ; 0043H  print the text at HL, up to a 0 byte
SYS_PUTDEC:     JMP     PUTDEC  ; 0046H  print HL as a decimal number
SYS_NEWLINE:    JMP     NEWLINE ; 0049H  move to the start of the next line
SYS_GETCHAR:    JMP     GETCHAR ; 004CH  wait for a key; return it in A
SYS_PUTHEX:     JMP     PUTHEX  ; 004FH  print A as two hex digits
SYS_KEYHIT:     JMP     KEYHIT  ; 0052H  A = how many keys are waiting (Z if none)
SYS_UPTIME:     JMP     UPTIME  ; 0055H  HL = seconds since power-on, A = hundredths
SYS_MOUSE:      JMP     MOUSE   ; 0058H  where the mouse is: H = row, L = column; A = buttons
SYS_CLICK:      JMP     CLICK   ; 005BH  a left click? NZ: yes, at H = row, L = column. Z: no
SYS_CLS:        JMP     CLS     ; 005EH  clear the screen; the cursor goes to the top left
SYS_GOTOXY:     JMP     GOTOXY  ; 0061H  move the cursor to row H, column L
; The file calls (filecalls.asm): a file is named by the text at HL, as NAME.EXT and a 0.
; They print nothing; on a failure they return CY, with an error number in A.
SYS_FLOAD:      JMP     FLOAD   ; 0064H  load the file into memory at DE, if it is at most
                                ;        BC bytes long; HL = its length
SYS_FSAVE:      JMP     FSAVE   ; 0067H  save BC bytes from DE as the file (replacing it)
SYS_FDEL:       JMP     FDEL    ; 006AH  delete the file
SYS_FDIR:       JMP     FDIR    ; 006DH  the next file, from directory entry A (0 to start):
                                ;        its name to DE, HL = its length, A = the next entry;
                                ;        CY and A = 0 when there are no more
SYS_ERRMSG:     JMP     ERRMSG  ; 0070H  HL = the message for error number A

;---------------------------------------------------------------------
; Boot
;---------------------------------------------------------------------
BOOT:   LXI     SP,STACK
        XRA     A               ; RAM holds anything after power-on: set our variables
        STA     KEYHEAD         ; the keyboard buffer is empty
        STA     KEYTAIL
        STA     CLICKED         ; no click yet
        STA     HUNDRTH         ; the clock starts at 0
        LXI     H,0
        SHLD    SECONDS
        CALL    CLS             ; an empty screen, the cursor at the top left
        MVI     A,1             ; show the mouse pointer
        OUT     POINTER
        MVI     A,TICKMS        ; start the timer...
        OUT     TIMER
        MVI     A,INT_ALL       ; ...let it, the keyboard and the mouse interrupt...
        OUT     INTMASK
        EI                      ; ...and allow interrupts
        LXI     H,BANNER
        CALL    PUTS
        JMP     SHELL

BANNER:     DB  '8080 OS v0.7',CR,LF
            DB  'Type HELP for a list of commands.',CR,LF,0

        INCLUDE shell.asm
        INCLUDE filecmds.asm
        INCLUDE fm.asm
        INCLUDE filecalls.asm
        INCLUDE fs.asm
        INCLUDE errors.asm
        INCLUDE disk.asm
        INCLUDE cmdline.asm
        INCLUDE console.asm
        INCLUDE interrupts.asm
        INCLUDE screen.asm
        INCLUDE mouse.asm

        END
