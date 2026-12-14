.intel_syntax noprefix
.section .text.entry,"ax",@progbits
.global entry
entry:
 push ebp
 mov ebp, esp
 push ebx
 push esi
 push edi
 and esp, -16
 sub esp, 16
 call 1f
1: pop eax
 .byte 0x2d
 .long 1b
 mov [esp], eax
 mov eax, [ebp+12]
 mov [esp+4], eax
 mov eax, [ebp+16]
 mov [esp+8], eax
 call setup
 test eax, eax
 lea esp, [ebp-12]
 pop edi
 pop esi
 pop ebx
 pop ebp
 jnz 2f
 push ebp
 mov ebp, esp
 push ebx
 push edi
 push esi
 .byte 0xe9
 .long 0x181d645 - . - 4
2: mov eax, 1
 ret
.org 0x100
.global entry_icon
entry_icon:
 push ebp
 mov ebp, esp
 push ebx
 push esi
 push edi
 and esp, -16
 sub esp, 16
 call 3f
3: pop eax
 .byte 0x2d
 .long 3b
 mov [esp], eax
 mov eax, [ebp+12]
 mov [esp+4], eax
 call local_recharge_icon
 test eax, eax
 lea esp, [ebp-12]
 pop edi
 pop esi
 pop ebx
 pop ebp
 jnz 4f
 push ebp
 mov ebp, esp
 push ebx
 push edi
 push esi
 .byte 0xe9
 .long 0x1b1baba - . - 4
4: ret
.org 0x200
.global entry_click
entry_click:
 push ebp
 mov ebp, esp
 push ebx
 push esi
 push edi
 and esp, -16
 sub esp, 16
 call 5f
5: pop eax
 .byte 0x2d
 .long 5b
 mov [esp], eax
 mov eax, [ebp+8]
 mov [esp+4], eax
 mov eax, [ebp+20]
 mov [esp+8], eax
 call local_recharge_click
 lea esp, [ebp-12]
 pop edi
 pop esi
 pop ebx
 pop ebp
 ret

