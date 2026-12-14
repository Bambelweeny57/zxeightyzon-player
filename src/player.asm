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

        ld hl,song_tokens
        ld (ptr),hl
        ld hl,ref_stack
        ld (ref_sp),hl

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

; Play one frame of the stream.
play_frame:
        ld hl,(ptr)
.token:
        ld a,(hl)
        add a,a                 ; C = bit 7, S = bit 6
        jr c,.special
        ld c,(hl)               ; C = bits 0-5: registers 8-13
        inc hl
        jp p,.high              ; bit 6 clear: no registers 0-7

        ld d,(hl)               ; D = registers 0-7
        inc hl
        ld e,0
        ld b,8
.low:   rr d
        jr nc,.low_skip
        ld a,e
        out (AY_LATCH),a
        ld a,(hl)
        inc hl
        out (AY_DATA),a
.low_skip:
        inc e
        djnz .low

.high:  ld e,8
        ld b,6
.hi:    rr c
        jr nc,.hi_skip
        ld a,e
        out (AY_LATCH),a
        ld a,(hl)
        inc hl
        out (AY_DATA),a
.hi_skip:
        inc e
        djnz .hi

        ; One token done. If inside references, count down the innermost; when it
        ; reaches 0, return to its caller, which has then also done one token.
        ex de,hl                ; DE = stream pointer
        ld hl,(ref_sp)
.count: ld a,l
        cp low ref_stack
        jr z,.store             ; stack empty: top level
        dec hl
        dec hl
        dec hl
        dec (hl)                ; tokens left
        jr nz,.keep
        inc hl                  ; finished: pop, DE = return address
        ld e,(hl)
        inc hl
        ld d,(hl)
        dec hl
        dec hl
        jr .count
.keep:  inc hl
        inc hl
        inc hl
.store: ld (ref_sp),hl
        ex de,hl
        ld (ptr),hl
        ret

.special:
        jp m,.end               ; 11xxxxxx: end of song
        ld a,(hl)               ; 10oooooo oooooooo nnnnnnnn: play n tokens at o
        and 0x3F
        ld d,a
        inc hl
        ld e,(hl)
        inc hl
        ld a,(hl)
        inc hl
        push hl                 ; push (n, return address)
        ld hl,(ref_sp)
        ld (hl),a
        inc hl
        pop bc
        ld (hl),c
        inc hl
        ld (hl),b
        inc hl
        ld (ref_sp),hl
        ld hl,song_tokens
        add hl,de
        jp .token

.end:   ld hl,(song_loop)       ; only ever at top level
        ld de,song_tokens
        add hl,de
        jp .token

STACK_DEPTH equ 8               ; = MAX_DEPTH in tools/ayconv.py
ptr:        dw 0
ref_sp:     dw 0
ref_stack:  ds STACK_DEPTH * 3
        ASSERT high ref_stack == high $        ; empty test compares the low byte only

; ---------------------------------------------------------------- song

song_loop:
        INCBIN "song.bin", 0, 2
song_tokens:
        INCBIN "song.bin", 2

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

        ; 16K ZX81: RAM ends at 0x8000; leave room for the machine stack
        ASSERT end_of_file < 0x7E00

        SAVEBIN "build/player.p", sysvars, end_of_file - sysvars
