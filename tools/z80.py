"""A small Z80 emulator in pure Python, for running .ay tune players.

Documented instructions plus the usual undocumented ones (IXH/IXL/IYH/IYL, SLL,
DDCB/FDCB results copied to a register, OUT (C),0). Flags include the X/Y bits
for most instructions. No T-state timing: callers run until HALT.
"""

S, Z, Y, H, X, PV, N, C = 0x80, 0x40, 0x20, 0x10, 0x08, 0x04, 0x02, 0x01

SZ53 = [(v & (S | Y | X)) | (Z if v == 0 else 0) for v in range(256)]
PAR = [0 if bin(v).count("1") & 1 else PV for v in range(256)]
SZ53P = [SZ53[v] | PAR[v] for v in range(256)]

B_, C_, D_, E_, H_, L_, A_ = 0, 1, 2, 3, 4, 5, 7


class Z80:
    def __init__(self, mem=None):
        self.mem = mem if mem is not None else bytearray(65536)
        self.r = [0] * 8            # B C D E H L - A
        self.f = 0
        self.alt = [0] * 8          # B' C' D' E' H' L' - A'
        self.alt_f = 0
        self.ix = self.iy = 0
        self.sp = self.pc = 0
        self.i = self.rr = 0
        self.iff1 = self.iff2 = 0
        self.im = 0
        self.halted = False
        self.out = lambda port, value: None
        self.inp = lambda port: 0xFF

    # ------------------------------------------------------------ helpers
    def fetch(self):
        v = self.mem[self.pc]
        self.pc = (self.pc + 1) & 0xFFFF
        return v

    def fetch16(self):
        lo = self.fetch()
        return lo | (self.fetch() << 8)

    def fetch_d(self):
        d = self.fetch()
        return d - 256 if d > 127 else d

    def rd16(self, a):
        return self.mem[a] | (self.mem[(a + 1) & 0xFFFF] << 8)

    def wr(self, a, v):
        self.mem[a] = v

    def wr16(self, a, v):
        self.mem[a] = v & 0xFF
        self.mem[(a + 1) & 0xFFFF] = v >> 8

    def push(self, v):
        self.sp = (self.sp - 2) & 0xFFFF
        self.wr16(self.sp, v)

    def pop(self):
        v = self.rd16(self.sp)
        self.sp = (self.sp + 2) & 0xFFFF
        return v

    def get_rp(self, p, xy=None):           # BC DE HL SP
        r = self.r
        if p == 0:
            return (r[B_] << 8) | r[C_]
        if p == 1:
            return (r[D_] << 8) | r[E_]
        if p == 2:
            return self.get_hl(xy)
        return self.sp

    def set_rp(self, p, v, xy=None):
        r = self.r
        if p == 0:
            r[B_], r[C_] = v >> 8, v & 0xFF
        elif p == 1:
            r[D_], r[E_] = v >> 8, v & 0xFF
        elif p == 2:
            self.set_hl(v, xy)
        else:
            self.sp = v

    def get_hl(self, xy=None):
        if xy == "ix":
            return self.ix
        if xy == "iy":
            return self.iy
        return (self.r[H_] << 8) | self.r[L_]

    def set_hl(self, v, xy=None):
        if xy == "ix":
            self.ix = v
        elif xy == "iy":
            self.iy = v
        else:
            self.r[H_], self.r[L_] = v >> 8, v & 0xFF

    def get_r(self, i, xy=None):            # never i == 6
        if xy and i in (4, 5):
            v = self.ix if xy == "ix" else self.iy
            return v >> 8 if i == 4 else v & 0xFF
        return self.r[i]

    def set_r(self, i, v, xy=None):
        if xy and i in (4, 5):
            old = self.ix if xy == "ix" else self.iy
            new = ((v << 8) | (old & 0xFF)) if i == 4 else ((old & 0xFF00) | v)
            if xy == "ix":
                self.ix = new
            else:
                self.iy = new
        else:
            self.r[i] = v

    def addr_hl(self, xy):
        if xy:
            return (self.get_hl(xy) + self.fetch_d()) & 0xFFFF
        return self.get_hl()

    def cond(self, y):
        f = self.f
        return (not f & Z, f & Z, not f & C, f & C, not f & PV, f & PV, not f & S, f & S)[y]

    # ------------------------------------------------------------ ALU
    def alu(self, op, v):
        a = self.r[A_]
        if op in (0, 1):                    # ADD, ADC
            c = self.f & C if op == 1 else 0
            res = a + v + c
            self.f = (SZ53[res & 0xFF] | (C if res > 0xFF else 0) | ((a ^ v ^ res) & H)
                      | (PV if (a ^ res) & (v ^ res) & 0x80 else 0))
            self.r[A_] = res & 0xFF
        elif op in (2, 3, 7):               # SUB, SBC, CP
            c = self.f & C if op == 3 else 0
            res = a - v - c
            f = (N | (C if res < 0 else 0) | ((a ^ v ^ res) & H)
                 | (PV if (a ^ v) & (a ^ res) & 0x80 else 0))
            if op == 7:
                self.f = f | (SZ53[res & 0xFF] & (S | Z)) | (v & (X | Y))
            else:
                self.f = f | SZ53[res & 0xFF]
                self.r[A_] = res & 0xFF
        elif op == 4:
            a &= v
            self.r[A_] = a
            self.f = SZ53P[a] | H
        elif op == 5:
            a ^= v
            self.r[A_] = a
            self.f = SZ53P[a]
        else:
            a |= v
            self.r[A_] = a
            self.f = SZ53P[a]

    def inc8(self, v):
        res = (v + 1) & 0xFF
        self.f = (self.f & C) | SZ53[res] | (H if (v & 0xF) == 0xF else 0) | (PV if v == 0x7F else 0)
        return res

    def dec8(self, v):
        res = (v - 1) & 0xFF
        self.f = (self.f & C) | N | SZ53[res] | (H if (v & 0xF) == 0 else 0) | (PV if v == 0x80 else 0)
        return res

    def add16(self, a, b):
        res = a + b
        self.f = ((self.f & (S | Z | PV)) | ((res >> 8) & (X | Y)) | (C if res > 0xFFFF else 0)
                  | (((a ^ b ^ res) >> 8) & H))
        return res & 0xFFFF

    def adc16(self, a, b):
        res = a + b + (self.f & C)
        r16 = res & 0xFFFF
        self.f = ((r16 >> 8) & (S | X | Y) | (Z if r16 == 0 else 0) | (C if res > 0xFFFF else 0)
                  | (((a ^ b ^ res) >> 8) & H) | (PV if (a ^ res) & (b ^ res) & 0x8000 else 0))
        return r16

    def sbc16(self, a, b):
        res = a - b - (self.f & C)
        r16 = res & 0xFFFF
        self.f = (N | (r16 >> 8) & (S | X | Y) | (Z if r16 == 0 else 0) | (C if res < 0 else 0)
                  | (((a ^ b ^ res) >> 8) & H) | (PV if (a ^ b) & (a ^ res) & 0x8000 else 0))
        return r16

    def rot(self, y, v):
        c = self.f & C
        if y == 0:      # RLC
            c = v >> 7
            v = ((v << 1) | c) & 0xFF
        elif y == 1:    # RRC
            c = v & 1
            v = (v >> 1) | (c << 7)
        elif y == 2:    # RL
            v, c = ((v << 1) | c) & 0xFF, v >> 7
        elif y == 3:    # RR
            v, c = (v >> 1) | (c << 7), v & 1
        elif y == 4:    # SLA
            c = v >> 7
            v = (v << 1) & 0xFF
        elif y == 5:    # SRA
            c = v & 1
            v = (v >> 1) | (v & 0x80)
        elif y == 6:    # SLL (undocumented)
            c = v >> 7
            v = ((v << 1) | 1) & 0xFF
        else:           # SRL
            c = v & 1
            v >>= 1
        self.f = SZ53P[v] | c
        return v

    # ------------------------------------------------------------ execution
    def interrupt(self):
        if not self.iff1:
            return False
        self.halted = False
        self.iff1 = self.iff2 = 0
        self.push(self.pc)
        if self.im == 2:
            self.pc = self.rd16((self.i << 8) | 0xFF)
        else:
            self.pc = 0x38
        return True

    def step(self):
        self.rr = (self.rr & 0x80) | ((self.rr + 1) & 0x7F)
        op = self.fetch()
        if op == 0xDD or op == 0xFD:
            xy = "ix" if op == 0xDD else "iy"
            op = self.fetch()
            while op in (0xDD, 0xFD):       # repeated prefixes: last one wins
                xy = "ix" if op == 0xDD else "iy"
                op = self.fetch()
            if op == 0xCB:
                self.exec_xycb(xy)
            elif op == 0xED:
                self.exec_ed()
            else:
                self.exec_main(op, xy)
        elif op == 0xCB:
            self.exec_cb()
        elif op == 0xED:
            self.exec_ed()
        else:
            self.exec_main(op, None)

    def exec_main(self, op, xy):
        x, y, z = op >> 6, (op >> 3) & 7, op & 7
        p, q = y >> 1, y & 1
        r = self.r
        if x == 1:
            if op == 0x76:
                self.halted = True
            elif z == 6:
                r[y] = self.mem[self.addr_hl(xy)]          # LD r,(IX+d): real H/L
            elif y == 6:
                self.wr(self.addr_hl(xy), r[z])
            else:
                self.set_r(y, self.get_r(z, xy), xy)
        elif x == 2:
            v = self.mem[self.addr_hl(xy)] if z == 6 else self.get_r(z, xy)
            self.alu(y, v)
        elif x == 0:
            if z == 0:
                if y == 0:
                    pass
                elif y == 1:
                    r[A_], self.alt[A_] = self.alt[A_], r[A_]
                    self.f, self.alt_f = self.alt_f, self.f
                elif y == 2:
                    d = self.fetch_d()
                    r[B_] = (r[B_] - 1) & 0xFF
                    if r[B_]:
                        self.pc = (self.pc + d) & 0xFFFF
                else:
                    d = self.fetch_d()
                    if y == 3 or self.cond(y - 4):
                        self.pc = (self.pc + d) & 0xFFFF
            elif z == 1:
                if q == 0:
                    self.set_rp(p, self.fetch16(), xy)
                else:
                    self.set_hl(self.add16(self.get_hl(xy), self.get_rp(p, xy)), xy)
            elif z == 2:
                if p == 0:
                    a = self.get_rp(0)
                elif p == 1:
                    a = self.get_rp(1)
                else:
                    a = self.fetch16()
                if p == 2:
                    if q == 0:
                        self.wr16(a, self.get_hl(xy))
                    else:
                        self.set_hl(self.rd16(a), xy)
                elif q == 0:
                    self.wr(a, r[A_])
                else:
                    r[A_] = self.mem[a]
            elif z == 3:
                v = self.get_rp(p, xy)
                self.set_rp(p, (v + (1 if q == 0 else -1)) & 0xFFFF, xy)
            elif z in (4, 5):
                fn = self.inc8 if z == 4 else self.dec8
                if y == 6:
                    a = self.addr_hl(xy)
                    self.wr(a, fn(self.mem[a]))
                else:
                    self.set_r(y, fn(self.get_r(y, xy)), xy)
            elif z == 6:
                if y == 6:
                    a = self.addr_hl(xy)
                    self.wr(a, self.fetch())
                else:
                    self.set_r(y, self.fetch(), xy)
            else:
                a, f = r[A_], self.f
                if y == 0:
                    a = ((a << 1) | (a >> 7)) & 0xFF
                    f = (f & (S | Z | PV)) | (a & (X | Y)) | (a & 1)
                elif y == 1:
                    c = a & 1
                    a = (a >> 1) | (c << 7)
                    f = (f & (S | Z | PV)) | (a & (X | Y)) | c
                elif y == 2:
                    c = a >> 7
                    a = ((a << 1) | (f & C)) & 0xFF
                    f = (f & (S | Z | PV)) | (a & (X | Y)) | c
                elif y == 3:
                    c = a & 1
                    a = (a >> 1) | ((f & C) << 7)
                    f = (f & (S | Z | PV)) | (a & (X | Y)) | c
                elif y == 4:            # DAA
                    diff, c = 0, f & C
                    if f & H or (a & 0xF) > 9:
                        diff |= 6
                    if c or a > 0x99:
                        diff |= 0x60
                        c = C
                    if f & N:
                        hf = H if (f & H) and (a & 0xF) < 6 else 0
                        a = (a - diff) & 0xFF
                    else:
                        hf = H if (a & 0xF) > 9 else 0
                        a = (a + diff) & 0xFF
                    f = SZ53P[a] | (f & N) | c | hf
                elif y == 5:
                    a ^= 0xFF
                    f = (f & (S | Z | PV | C)) | H | N | (a & (X | Y))
                elif y == 6:
                    f = (f & (S | Z | PV)) | C | (a & (X | Y))
                else:
                    f = (f & (S | Z | PV)) | ((f & C) << 4) | ((f & C) ^ C) | (a & (X | Y))
                r[A_], self.f = a, f
        else:   # x == 3
            if z == 0:
                if self.cond(y):
                    self.pc = self.pop()
            elif z == 1:
                if q == 0:
                    v = self.pop()
                    if p == 3:
                        r[A_], self.f = v >> 8, v & 0xFF
                    else:
                        self.set_rp(p, v, xy)
                elif p == 0:
                    self.pc = self.pop()
                elif p == 1:
                    for i in (0, 1, 2, 3, 4, 5):
                        r[i], self.alt[i] = self.alt[i], r[i]
                elif p == 2:
                    self.pc = self.get_hl(xy)
                else:
                    self.sp = self.get_hl(xy)
            elif z == 2:
                a = self.fetch16()
                if self.cond(y):
                    self.pc = a
            elif z == 3:
                if y == 0:
                    self.pc = self.fetch16()
                elif y == 2:
                    n = self.fetch()
                    self.out((r[A_] << 8) | n, r[A_])
                elif y == 3:
                    n = self.fetch()
                    r[A_] = self.inp((r[A_] << 8) | n)
                elif y == 4:
                    v = self.rd16(self.sp)
                    self.wr16(self.sp, self.get_hl(xy))
                    self.set_hl(v, xy)
                elif y == 5:
                    r[D_], r[H_] = r[H_], r[D_]
                    r[E_], r[L_] = r[L_], r[E_]
                elif y == 6:
                    self.iff1 = self.iff2 = 0
                elif y == 7:
                    self.iff1 = self.iff2 = 1
            elif z == 4:
                a = self.fetch16()
                if self.cond(y):
                    self.push(self.pc)
                    self.pc = a
            elif z == 5:
                if q == 0:
                    if p == 3:
                        self.push((r[A_] << 8) | self.f)
                    else:
                        self.push(self.get_rp(p, xy))
                else:       # p == 0: CALL nn (prefixes handled in step)
                    a = self.fetch16()
                    self.push(self.pc)
                    self.pc = a
            elif z == 6:
                self.alu(y, self.fetch())
            else:
                self.push(self.pc)
                self.pc = y * 8

    def exec_cb(self):
        op = self.fetch()
        x, y, z = op >> 6, (op >> 3) & 7, op & 7
        if z == 6:
            a = self.get_hl()
            v = self.mem[a]
        else:
            v = self.r[z]
        if x == 1:
            self.bit(y, v)
            return
        if x == 0:
            v = self.rot(y, v)
        elif x == 2:
            v &= ~(1 << y) & 0xFF
        else:
            v |= 1 << y
        if z == 6:
            self.wr(a, v)
        else:
            self.r[z] = v

    def exec_xycb(self, xy):
        a = (self.get_hl(xy) + self.fetch_d()) & 0xFFFF
        op = self.fetch()
        x, y, z = op >> 6, (op >> 3) & 7, op & 7
        v = self.mem[a]
        if x == 1:
            self.bit(y, v)
            return
        if x == 0:
            v = self.rot(y, v)
        elif x == 2:
            v &= ~(1 << y) & 0xFF
        else:
            v |= 1 << y
        self.wr(a, v)
        if z != 6:
            self.r[z] = v

    def bit(self, b, v):
        zero = not (v >> b) & 1
        self.f = ((self.f & C) | H | (v & (X | Y)) | ((Z | PV) if zero else 0)
                  | (S if b == 7 and not zero else 0))

    def exec_ed(self):
        op = self.fetch()
        x, y, z = op >> 6, (op >> 3) & 7, op & 7
        p, q = y >> 1, y & 1
        r = self.r
        bc = (r[B_] << 8) | r[C_]
        if x == 1:
            if z == 0:
                v = self.inp(bc)
                self.f = (self.f & C) | SZ53P[v]
                if y != 6:
                    r[y] = v
            elif z == 1:
                self.out(bc, 0 if y == 6 else r[y])
            elif z == 2:
                hl = self.get_hl()
                self.set_hl(self.sbc16(hl, self.get_rp(p)) if q == 0 else self.adc16(hl, self.get_rp(p)))
            elif z == 3:
                a = self.fetch16()
                if q == 0:
                    self.wr16(a, self.get_rp(p))
                else:
                    self.set_rp(p, self.rd16(a))
            elif z == 4:
                v = r[A_]
                r[A_] = 0
                self.alu(2, v)
            elif z == 5:
                self.pc = self.pop()
                self.iff1 = self.iff2
            elif z == 6:
                self.im = (0, 0, 1, 2, 0, 0, 1, 2)[y]
            else:
                if y == 0:
                    self.i = r[A_]
                elif y == 1:
                    self.rr = r[A_]
                elif y in (2, 3):
                    r[A_] = self.i if y == 2 else self.rr
                    self.f = (self.f & C) | SZ53[r[A_]] | (PV if self.iff2 else 0)
                elif y in (4, 5):
                    hl = self.get_hl()
                    m, a = self.mem[hl], r[A_]
                    if y == 4:      # RRD
                        self.wr(hl, ((a << 4) | (m >> 4)) & 0xFF)
                        a = (a & 0xF0) | (m & 0x0F)
                    else:           # RLD
                        self.wr(hl, ((m << 4) | (a & 0x0F)) & 0xFF)
                        a = (a & 0xF0) | (m >> 4)
                    r[A_] = a
                    self.f = (self.f & C) | SZ53P[a]
        elif x == 2 and z <= 3 and y >= 4:
            dec = y & 1
            repeat = y >= 6
            while True:
                hl = self.get_hl()
                step = -1 if dec else 1
                if z == 0:      # LDI/LDD
                    de = self.get_rp(1)
                    v = self.mem[hl]
                    self.wr(de, v)
                    self.set_rp(1, (de + step) & 0xFFFF)
                    bc = (bc - 1) & 0xFFFF
                    n = (v + r[A_]) & 0xFF
                    self.f = ((self.f & (S | Z | C)) | (PV if bc else 0) | (n & X) | ((n << 4) & Y))
                    done = bc == 0
                elif z == 1:    # CPI/CPD
                    v = self.mem[hl]
                    res = (r[A_] - v) & 0xFF
                    bc = (bc - 1) & 0xFFFF
                    self.f = ((self.f & C) | N | (SZ53[res] & (S | Z)) | ((r[A_] ^ v ^ res) & H)
                              | (PV if bc else 0))
                    done = bc == 0 or res == 0
                elif z == 2:    # INI/IND
                    v = self.inp(bc)
                    self.wr(hl, v)
                    bc = (bc - 0x100) & 0xFFFF
                    self.f = N | SZ53[bc >> 8]
                    done = (bc >> 8) == 0
                else:           # OUTI/OUTD
                    v = self.mem[hl]
                    bc = (bc - 0x100) & 0xFFFF
                    self.out(bc, v)
                    self.f = N | SZ53[bc >> 8]
                    done = (bc >> 8) == 0
                self.set_hl((hl + step) & 0xFFFF)
                r[B_], r[C_] = bc >> 8, bc & 0xFF
                if not repeat or done:
                    break
