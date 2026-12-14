.intel_syntax noprefix
.section .text
.global entry
entry:
 pushfd
 pushad
 sub esp, 32
 cmp word ptr [esi+0x6a], 3
 jne done
 call pc
pc:
 pop ebp
 .byte 0x81, 0xc5
 .long cache-pc
 mov edi, [ebp]
 test edi, edi
 jne ready
 mov eax, 295
 mov ebx, -100
 call pc2
pc2:
 pop ecx
 .byte 0x81, 0xc1
 .long path-pc2
 xor edx, edx
 xor esi, esi
 int 0x80
 mov edi, 20
 test eax, eax
 js publish
 mov ebx, eax
 mov ecx, esp
 mov edx, 5
 mov eax, 3
 int 0x80
 mov edx, eax
 mov eax, 6
 int 0x80
 cmp edx, 4
 jne publish
 cmp dword ptr [esp], 1
 jne publish
 mov edi, 1
publish:
 xor eax, eax
 lock cmpxchg dword ptr [ebp], edi
 je ready
 mov edi, eax
ready:
 cmp edi, 20
 jne done
 # pushad saved original ESI at [esp + 36]
 mov esi, [esp+36]
 movdqu [esp], xmm0
 stmxcsr [esp+16]
 mov dword ptr [esp+20], 0x1f80
 ldmxcsr [esp+20]
 call pc3
pc3:
 pop ebp
 .byte 0x81, 0xc5
 .long scale-pc3
 .macro channel field
 mov eax, [esi+\field]
 test eax, eax
 je 1f
 cmp eax, 0x7f800000
 jae 1f
 movd xmm0, eax
 mulss xmm0, [ebp]
 movd eax, xmm0
 cmp eax, 0x7f800000
 jb 2f
 mov eax, 0x7f7fffff
2: mov [esi+\field], eax
1:
 .endm
 channel 8
 channel 12
 channel 20
 channel 16
 ldmxcsr [esp+16]
 movdqu xmm0, [esp]
done:
 add esp, 32
 popad
 popfd
 mov dword ptr [esi+0xdc], 2
 jmp resume
scale: .long 0x41a00000
path: .asciz "/data/data/com.miHoYo.bh3oversea/files/damage-mode.bin"
