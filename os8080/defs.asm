;=====================================================================
; 8080 OS - defs.asm: names for what the whole ROM uses: the I/O ports,
; some characters, the file system's layout, and where the OS keeps its
; variables in RAM. (Only EQUs: this file makes no bytes.)
;=====================================================================

CONSTAT EQU     00H             ; console status port: bit 0 = a key is waiting
CONSOLE EQU     01H             ; console data port: OUT prints, IN reads a key
CR      EQU     0DH             ; carriage return (the Enter key)
LF      EQU     0AH             ; line feed
BS      EQU     08H             ; backspace
DEL     EQU     7FH             ; delete (some keyboards send this for backspace)
ESC     EQU     1BH             ; the Esc key
STACK   EQU     0000H           ; first PUSH writes FFFFH and FFFEH, the top of RAM

; The keys that type nothing send codes from 80H up (see cpu8080/keys.py)
K_UP    EQU     80H
K_DOWN  EQU     81H
K_LEFT  EQU     82H
K_RIGHT EQU     83H

; The interrupt controller and timer (see cpu8080/interrupts.py)
INTMASK EQU     08H             ; which sources may interrupt: bit 0 timer, 1 keyboard, 2 mouse
TIMER   EQU     0AH             ; timer period in milliseconds (0 = off)
INT_ALL EQU     07H             ; the timer, the keyboard and the mouse
INT_NOKEY EQU   05H             ; all but the keyboard
TICKMS  EQU     10              ; a timer tick every 10 ms: 100 a second

; The screen and the mouse (see cpu8080/screen.py)
SCREEN  EQU     0E000H          ; video memory: 80 x 25 characters, row by row
COLS    EQU     80
ROWS    EQU     25
INVERSE EQU     80H             ; bit 7 of a character: show it in inverse video
CURCOL  EQU     20H             ; OUT: the cursor's column
CURROW  EQU     21H             ; OUT: the cursor's row
MOUSEX  EQU     24H             ; IN: the mouse's column
MOUSEY  EQU     25H             ; IN: the mouse's row
MOUSEB  EQU     26H             ; IN: the buttons held now (bit 0 left, bit 1 right)
POINTER EQU     27H             ; OUT: bit 0 = show the mouse pointer
PRESSES EQU     28H             ; IN: the buttons pressed since we last looked
; Some of the screen's graphics characters (codes 01H-1FH)
G_TL    EQU     01H             ; single lines: top left corner...
G_TR    EQU     02H             ; ...top right...
G_BL    EQU     03H             ; ...bottom left...
G_BR    EQU     04H             ; ...bottom right
G_H     EQU     05H             ; a line across
G_V     EQU     06H             ; a line down
G_DH    EQU     0FH             ; double lines: across...
G_DV    EQU     10H             ; ...down...
G_DTL   EQU     11H             ; ...and the corners
G_DTR   EQU     12H
G_DBL   EQU     13H
G_DBR   EQU     14H
G_PLAY  EQU     1DH             ; a triangle pointing right

; The disk (see cpu8080/disk.py)
DSKLO   EQU     10H             ; OUT: sector number, low byte
DSKHI   EQU     11H             ; OUT: sector number, high byte
DSKCMD  EQU     12H             ; OUT: command; IN: status (bit 0 error, bit 7 busy)
DSKDATA EQU     13H             ; IN/OUT: the sector buffer, one byte at a time
DSKSZLO EQU     14H             ; IN: the disk's size in sectors, low byte
DSKSZHI EQU     15H             ; IN: the disk's size in sectors, high byte
DREAD   EQU     01H             ; command: read the sector into the buffer
DWRITE  EQU     02H             ; command: write the buffer to the sector

; The file system layout
DIRSEC  EQU     1               ; the directory is in sectors 1-4
DIRSECS EQU     4
DATASEC EQU     5               ; file data starts at sector 5
DIRENTS EQU     64              ; directory entries
ENTSIZE EQU     16              ; bytes per entry: name 8, type 3, flags 1, start 2, length 2
INUSE_F EQU     01H             ; flags: the entry is in use

; Errors. The file calls give programs these numbers (in A); ERRMSG gives the message.
E_DISK    EQU   1               ; a disk error, or no disk at all
E_NOTFS   EQU   2               ; the disk is not formatted
E_NOFILE  EQU   3               ; no such file
E_NAME    EQU   4               ; not a good file name
E_FULL    EQU   5               ; no room on the disk
E_DIRFULL EQU   6               ; no room in the directory
E_TOOBIG  EQU   7               ; the file does not fit in the memory given for it
E_NOTCOM  EQU   8               ; RUN: not a .COM file
E_PROGBIG EQU   9               ; RUN: the program does not fit in memory
E_LAST    EQU   9               ; (the highest number)

; RAM used by the OS
LINE    EQU     2000H           ; the command line typed at the prompt
LINEMAX EQU     40              ; at most this many characters (plus a 0 at the end)
FNAME   EQU     2030H           ; a file name, as stored in the directory (11 bytes)
FSSIZE  EQU     2040H           ; the disk's size in sectors (from its header)
FSECT   EQU     2042H           ; the next sector of a file to read or write
FLEN    EQU     2044H           ; bytes of the file still to read or write
SIZE    EQU     2046H           ; a file's size, for messages
ADDR    EQU     2048H           ; where in memory LOAD and SAVE are
NSECT   EQU     204AH           ; how many sectors a new file needs
CAND    EQU     204CH           ; ALLOC: the first sector being tried
ESTART  EQU     204EH           ; ALLOC: a file's first sector...
EEND    EQU     2050H           ; ...and the sector after its last one
NFILES  EQU     2052H           ; DIR: files counted
LASTCH  EQU     2053H           ; TYPE: the last character shown
CURX    EQU     2054H           ; the cursor on the screen: column (0-79)...
QUIET   EQU     2055H           ; not 0: failures print no message (FAIL)
CURY    EQU     2056H           ; ...and row (0-24)
ERRNUM  EQU     2057H           ; the number of the last error (FAIL)
HUNDRTH EQU     2058H           ; the clock: hundredths of a second (0-99)...
SECONDS EQU     2059H           ; ...and whole seconds since power-on (2 bytes)
KEYHEAD EQU     205BH           ; the keyboard buffer: where the next key to take is (0-15)...
KEYTAIL EQU     205CH           ; ...and where the next key that comes in goes (0-15)
CLICKED EQU     205DH           ; not 0: a left click is waiting...
CLICKX  EQU     205EH           ; ...in this column...
CLICKY  EQU     205FH           ; ...and this row
FMCOUNT EQU     2060H           ; FILES: how many files are on the screen...
FMSEL   EQU     2061H           ; ...the one chosen (its number)...
FMLIST  EQU     2062H           ; ...and their directory entries (2 bytes each, to 2091H)
NAMEBUF EQU     20A0H           ; a file name as text: NAME.EXT and a 0 (13 bytes)
KEYBUF EQU     20F0H          ; the keyboard buffer: 16 bytes, all in one page
KEYMASK EQU     0FH             ; for wrapping round the 16 places
DIRBUF  EQU     0F800H          ; the directory, read from the disk (4 sectors)
SECBUF  EQU     0FC00H          ; one sector (starts at xx00H: L counts through it)

PROGRAM EQU     2100H           ; RUN loads programs here
PROGMAX EQU     SCREEN-PROGRAM  ; the biggest program that fits below video memory

FMTOP   EQU     2               ; FILES: the icons start on row 2...
FMCOLS  EQU     6               ; ...6 to a row...
FMMAX   EQU     24              ; ...and there is room for 24
FMCELLW EQU     13              ; each icon has 13 columns...
FMCELLH EQU     5               ; ...and 5 rows: 3 for its picture, 1 for its name, 1 empty
FMEXITX EQU     72              ; FILES: the [ Exit ] button starts in this column of row 0

SUMMAX  EQU     361             ; 1 + 2 + ... + 361 is the biggest sum that fits in 16 bits
