Welcome to 8080 OS!

This disk is a file on your PC (disk.img). The 8080 reads and writes
it in 256-byte sectors, through I/O ports 10H to 15H.

Try these:
  FILES                the files as icons: click one (or use the arrows
                       and Enter) to run a program or edit a file
  EDIT NOTES.TXT       write some notes: Ctrl+S saves, Esc leaves
  DIR                  list the files
  HI                   run the program HI.COM
  ECHO HELLO THERE     run ECHO.COM; it prints what comes after its name
  CLOCK                a clock, kept by the timer interrupt (a key stops it)
  PRIMES 2000          the primes up to 2000: a sieve, in 8080 assembly
  LIFE                 the Game of Life on the whole screen (a key stops it)
  GUESS                a number guessing game: too low, too high, 7 guesses are enough
  UPTIME               the same time, from the shell
  TYPE HI.ASM          show the source of HI
  LOAD HI.COM 3000     copy a file into memory...
  MEM 3000             ...and look at it
  SAVE MINE 3000 20    save 20H bytes of memory as a file
  DEL MINE             and delete it again

Programs (.COM files) are loaded at 2100H and end with RET. They use
the system calls in the ROM to print, to read keys and the mouse, and
to load and save files; see HI.ASM, ECHO.ASM and EDIT.ASM.

From the PC:  python -m fs8080 disk.img dir
