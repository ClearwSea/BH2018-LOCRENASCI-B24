package local.bh3.server19probe;

import java.io.ByteArrayInputStream;
import static local.bh3.server19probe.AbiCheck.*;
import static local.bh3.server19probe.AbiCheck.Result.*;

public final class AbiCheckTest {
    static void expect(Result expected,String target,String soc,int cores,boolean tango,boolean is64,String... abis) {
        Result actual = decide(target,abis,is64,soc,cores,tango);
        if (expected != actual) throw new AssertionError(expected + " != " + actual);
    }
    public static void main(String[] args) throws Exception {
        expect(OK,ARM,"msm8998",-1,false,false,"arm64-v8a",ARM);
        expect(OK,ARM,"SM8250",2,false,false,ARM);
        for (String chip : new String[]{"SM8450","SM8475","SM8550-AB"})
            expect(PARTIAL,ARM,chip,-1,false,false,ARM);
        expect(PARTIAL,ARM,"unknown",coverage("0-2,4","0-7"),false,false,ARM);
        expect(OK,ARM,"SM8550",coverage("0-3,4-7","0-7"),false,false,ARM);
        expect(TRANSLATED,ARM,"SM8750",-1,false,false,ARM);
        expect(TRANSLATED,ARM,"unknown",-1,true,false,"arm64-v8a");
        expect(NO_32,ARM,"unknown",-1,false,true,"arm64-v8a");
        expect(UNKNOWN,ARM,"unknown",-1,false,true);
        expect(RISK,ARM,"Kirin 9010",-1,true,false,ARM);
        expect(RISK,ARM,"mt6991",-1,true,false,ARM);
        expect(OK,ARM,"mt6765",-1,false,false,ARM);
        expect(OK,X86,"qcom",-1,false,false,"x86_64",X86,ARM);
        expect(WRONG_ARM,ARM,"qcom",-1,false,false,"x86_64",X86,ARM);
        expect(WRONG_X86,X86,"qcom",-1,false,false,ARM);
        expect(BAD_PACKAGE,"invalid","",-1,false,false);
        if (coverage("0-8","0-7")!=-1 || coverage(null,"0-7")!=-1 || coverage("","0-7")!=0) throw new AssertionError();
        byte[] header = new byte[20];
        header[0] = 127; header[1] = 'E'; header[2] = 'L'; header[3] = 'F';
        header[4] = header[5] = 1;
        for (int machine : new int[]{3, 40, 62}) {
            header[18] = (byte) machine;
            String expected = machine == 3 ? X86 : machine == 40 ? ARM : "invalid";
            if (!expected.equals(elf(new ByteArrayInputStream(header)))) throw new AssertionError();
        }
        System.out.println("18 ABI decisions and 3 ELF cases passed");
    }
}
