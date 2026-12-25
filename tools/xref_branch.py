import sys, struct
bin_, base, target = sys.argv[1], int(sys.argv[2],16), int(sys.argv[3],16)
d = open(bin_,"rb").read()
hits=[]
for off in range(0, len(d)-2, 2):
    op = struct.unpack_from("<H", d, off)[0]
    pc = base + off
    t = None
    if (op & 0xF000) == 0xA000:      # bra
        disp = op & 0xFFF
        if disp & 0x800: disp -= 0x1000
        t = pc + 4 + disp*2
    elif (op & 0xF000) == 0xB000:    # bsr
        disp = op & 0xFFF
        if disp & 0x800: disp -= 0x1000
        t = pc + 4 + disp*2
    elif (op & 0xFF00) in (0x8900,0x8B00,0x8D00,0x8F00):  # bt/bf/bt.s/bf.s
        disp = op & 0xFF
        if disp & 0x80: disp -= 0x100
        t = pc + 4 + disp*2
    if t == target: hits.append(pc)
print("branches to %08X: %d" % (target, len(hits)))
for h in hits[:8]: print("  from %08X" % h)
