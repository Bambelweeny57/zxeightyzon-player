; zxeightyzon-player: AY tune player for the ZX81 + ZXEightyZON
;
; Builds a ZX81 .P file (memory image from 0x4009 VERSN to E_LINE):
;   1 REM <player + song data>
;   2 RAND USR 16514
; NXTLIN points at line 2, so the program runs as soon as it has loaded.
;
; Song stream (song.bin) is made by tools/ayconv.py; see its docstring for the format.
; The player runs in SLOW mode so the picture stays up, and waits for the FRAMES
; system variable to change to play one frame per 1/50 s.
;
; The ZX81's NMI display routine uses IX and AF' (and IY = 0x4000 for BASIC):
; don't touch them here.

        DEVICE NOSLOT64K

AY_LATCH    equ 0xDF            ; OUT (0xDF),A: select register (A7 = 1)
AY_DATA     equ 0x0F            ; OUT (0x0F),A: write register (A7 = 0)

LAST_K      equ 16421           ; keyboard, updated every frame in SLOW mode (0xFFFF = none)
FRAMES      equ 16436           ; counts down every frame

; ---------------------------------------------------------------- system variables

        org 0x4009
sysvars:
VERSN   db 0
E_PPC   dw 2
D_FILE  dw dfile
DF_CC   dw dfile + 1
VARS    dw vars
DEST    dw 0
E_LINE  dw end_of_file
CH_ADD  dw end_of_file + 4
X_PTR   dw 0
STKBOT  dw end_of_file + 5
STKEND  dw end_of_file + 5
BERG    db 0
MEM     dw MEMBOT
        db 0
DF_SZ   db 2
S_TOP   dw 2
LAST_K_ dw 0xFDBF
DB_ST   db 15
MARGIN  db 55                   ; PAL
NXTLIN  dw line2                ; autorun from line 2 after LOAD
OLDPPC  dw 0
FLAGX   db 0
STRLEN  dw 0
T_ADDR  dw 0x0C8D
SEED    dw 0
FRAMES_ dw 0xFFFF
COORDS  dw 0
PR_CC   db 0xBC
S_POSN  dw 0x1821
CDFLAG  db 0x40                 ; SLOW mode
PRBUFF  ds 32, 0
        db 0x76
MEMBOT  ds 30, 0
        dw 0

        ASSERT $ == 0x407D

; ---------------------------------------------------------------- 1 REM ...

line1:
        db 0, 1                 ; line number (big-endian)
        dw line1_end - line1_text
line1_text:
        db 0xEA                 ; REM

        ASSERT $ == 16514

; ---------------------------------------------------------------- player

start:
        call silence
.release:                       ; wait for the key that started us to be let go
        ld hl,(LAST_K)
        inc hl
        ld a,h
        or l
        jr nz,.release

        call init

.loop:
        ld hl,FRAMES            ; wait for the next frame
        ld a,(hl)
.wait:  cp (hl)
        jr z,.wait

        call play_frame

        ld hl,(LAST_K)          ; any key stops
        inc hl
        ld a,h
        or l
        jr z,.loop

silence:                        ; mixer: all off; volumes 0
        ld a,7
        out (AY_LATCH),a
        ld a,0x3F
        out (AY_DATA),a
        ld b,3
        ld a,8
.vol:   out (AY_LATCH),a
        ld c,a
        xor a
        out (AY_DATA),a
        ld a,c
        inc a
        djnz .vol
        ret

; Per-stream state, in one page above the program (not part of the .P file):
;   +0 frames to wait   +1 first register   +2 stream pointer
;   +4 low byte of the next free stack entry
;   +5 stack of STACK_DEPTH x (tokens left, return address)
WORK        equ 0x7D00
STREAMS     equ 9
STACK_DEPTH equ 5               ; = MAX_DEPTH in tools/ayconv.py
STATE_SIZE  equ 5 + STACK_DEPTH * 3
        ASSERT STREAMS * STATE_SIZE < 256

init:
        ld hl,WORK
        ld de,song_header
        ld bc,stream_regs
.stream:
        ld (hl),0
        inc l
        ld a,(bc)
        inc bc
        ld (hl),a
        inc l
        push bc
        push hl
        ex de,hl
        ld c,(hl)               ; start offset
        inc hl
        ld b,(hl)
        inc hl
        ex de,hl
        ld hl,song_data
        add hl,bc
        ld b,h
        ld c,l
        pop hl
        ld (hl),c
        inc l
        ld (hl),b
        inc l
        pop bc
        ld a,l
        inc a
        ld (hl),a               ; empty stack
        add a,STACK_DEPTH * 3
        ld l,a
        cp STREAMS * STATE_SIZE
        jr nz,.stream
        ret

stream_regs:                    ; = STREAMS in tools/ayconv.py
        db 0, 8, 2, 9, 4, 10, 6, 7, 11

; Play one frame of all streams.
play_frame:
        ld hl,WORK
.stream:
        ld a,(hl)
        or a
        jr z,.active
        dec (hl)
        jr .next

.active:
        inc l
        ld c,(hl)               ; C = register
        inc l
        ld e,(hl)
        inc l
        ld d,(hl)               ; DE = stream pointer
        inc l                   ; HL -> stack pointer field
.token:
        ld a,(de)
        inc de
        cp 0x40
        jr c,.event
        cp 0x80
        jr c,.idle
        cp 0xC0
        jr nc,.end

        and 0x3F                ; 10oooooo oooooooo nnnnnnnn: play n tokens at o
        push bc
        ld b,a
        ld a,(de)
        ld c,a
        inc de
        ld a,(de)
        inc de
        push hl
        ld l,(hl)               ; push (n, return address)
        ld (hl),a
        inc l
        ld (hl),e
        inc l
        ld (hl),d
        inc l
        ld a,l
        pop hl
        ld (hl),a
        ex de,hl
        ld hl,song_data
        add hl,bc
        ex de,hl
        pop bc
        jr .token

.end:   push hl                 ; 11000000 offset: end, go on at the loop point
        ex de,hl
        ld e,(hl)
        inc hl
        ld d,(hl)
        ld hl,song_data
        add hl,de
        ex de,hl
        pop hl
        jr .token

.idle:  and 0x3F                ; 01nnnnnn: n + 1 frames without changes
        ld b,a
        jr .done

.event: ld b,a                  ; 00mmmwww values: write registers, then wait w frames
        and 7
        push af
        srl b
        srl b
        srl b
.write: srl b
        jr nc,.skip
        ld a,c
        out (AY_LATCH),a
        ld a,(de)
        inc de
        out (AY_DATA),a
.skip:  inc c
        ld a,b
        or a
        jr nz,.write
        pop bc                  ; B = frames to wait

        ; One token done. If inside references, count down the innermost; when it
        ; reaches 0, return to its caller, which has then also done one token.
.done:  ld c,l                  ; C = low byte of the stack pointer field
.count: ld l,c
        ld a,(hl)
        dec a
        cp c
        jr z,.store             ; stack empty
        sub 2
        ld l,a
        dec (hl)
        jr nz,.store
        inc l
        ld e,(hl)
        inc l
        ld d,(hl)
        ld l,c
        ld (hl),a
        jr .count

.store: ld l,c
        dec l
        ld (hl),d
        dec l
        ld (hl),e
        dec l
        dec l
        ld (hl),b
.next:  ld a,l
        add a,STATE_SIZE
        ld l,a
        cp STREAMS * STATE_SIZE
        jp nz,.stream
        ret

; ---------------------------------------------------------------- song

song_header:
        INCBIN "song.bin", 0, STREAMS * 2
song_data:
        INCBIN "song.bin", STREAMS * 2

        db 0x76                 ; end of line 1
line1_end:

; ---------------------------------------------------------------- 2 RAND USR 16514

line2:
        db 0, 2
        dw line2_end - line2_text
line2_text:
        db 0xF9, 0xD4           ; RAND USR
        db 0x1D, 0x22, 0x21, 0x1D, 0x20    ; "16514"
        db 0x7E, 0x8F, 0x01, 0x04, 0x00, 0x00   ; 16514 as a 5-byte float
        db 0x76
line2_end:

; ---------------------------------------------------------------- display file

dfile:
        db 0x76
row = 0
        DUP 24
        INCBIN "screen.bin", row * 32, 32
        db 0x76
row = row + 1
        EDUP

vars:
        db 0x80
end_of_file:

        ; 16K ZX81: RAM ends at 0x8000. The player's state is at WORK, the machine
        ; stack above it; leave BASIC some room below.
        ASSERT end_of_file <= 0x7C80

        SAVEBIN "build/player.p", sysvars, end_of_file - sysvars
