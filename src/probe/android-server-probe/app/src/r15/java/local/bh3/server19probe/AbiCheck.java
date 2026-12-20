package local.bh3.server19probe;

import java.io.DataInputStream;
import java.io.IOException;
import java.io.InputStream;
import java.util.Arrays;
import java.util.List;

/** Keep the decision independent of Android so both directions can be tested on a JVM. */
final class AbiCheck {
    static final String ARM = "armeabi-v7a", X86 = "x86";
    enum Result { OK, UNKNOWN, WRONG_ARM, WRONG_X86, NO_32, PARTIAL, TRANSLATED, RISK, BAD_PACKAGE }

    static String elf(InputStream stream) throws IOException {
        byte[] header = new byte[20];
        new DataInputStream(stream).readFully(header);
        if (header[0] != 127 || header[1] != 'E' || header[2] != 'L' || header[3] != 'F'
                || header[4] != 1 || header[5] != 1 || header[19] != 0) return "invalid";
        return header[18] == 3 ? X86 : header[18] == 40 ? ARM : "invalid";
    }

    // -1 unknown, 0 no AArch32 cores, 1 some, 2 all.
    static int coverage(String capable, String possible) {
        if (capable == null || possible == null) return -1;
        try {
            java.util.BitSet all = cpus(possible), arm = cpus(capable);
            if (all.isEmpty()) return -1;
            if (arm.isEmpty()) return 0;
            if (arm.equals(all)) return 2;
            arm.andNot(all);
            return arm.isEmpty() ? 1 : -1;
        } catch (RuntimeException ignored) { return -1; }
    }

    private static java.util.BitSet cpus(String text) {
        java.util.BitSet bits = new java.util.BitSet();
        if (!text.trim().isEmpty()) for (String part : text.trim().split(",", -1)) {
            String[] range = part.split("-", -1);
            int a = Integer.parseInt(range[0]), b = Integer.parseInt(range[range.length-1]);
            if (range.length > 2 || b > 1023 || b < a) throw new IllegalArgumentException();
            bits.set(a, b+1);
        }
        return bits;
    }

    static Result decide(String target, String[] supported, boolean process64,
                         String soc, int cores, boolean tango) {
        List<String> abis = Arrays.asList(supported);
        boolean x86 = abis.contains(X86) || abis.contains("x86_64");
        boolean arm = abis.contains(ARM) || abis.contains("arm64-v8a");
        if (X86.equals(target)) {
            if (!x86 && arm) return Result.WRONG_X86;
            if (x86 && !abis.contains(X86) && !tango) return Result.NO_32;
            return abis.contains(X86) && !process64 ? Result.OK : Result.UNKNOWN;
        }
        if (!ARM.equals(target)) return Result.BAD_PACKAGE;
        if (x86) return Result.WRONG_ARM;
        String model = " " + soc.toUpperCase(java.util.Locale.ROOT).replace("KIRIN ", "KIRIN") + " ";
        if (model.matches(".*[^A-Z0-9](KIRIN(9000S|9000SL|9010|9020|9030)[A-Z]*|MT(6989|6991|6993)[A-Z]*|DIMENSITY ?(9300|9400|9500))[^A-Z0-9].*"))
            return Result.RISK;
        if (tango || cores == 0 || (cores < 0 && model.matches(".*\\bSM(8650|8750|8850)\\b.*")))
            return Result.TRANSLATED;
        if (!abis.contains(ARM)) return arm ? Result.NO_32 : Result.UNKNOWN;
        if (process64) return Result.UNKNOWN;
        if (cores == 1 || (cores < 0 && model.matches(".*\\bSM(8450|8475|8550)\\b.*")))
            return Result.PARTIAL;
        return Result.OK;
    }
}
