#!/system/bin/sh
# Run one of the phone's own hardware services the way its init runs it: with
# the compatibility libc++ its build expects, and keeping what it writes to
# stderr, which skyward otherwise discards. The first run's output from each
# program is also sent to the kernel log so the recovery's exported
# kernel.log carries it.
L=/skyward/hal.log
K=/dev/kmsg
p=$1
shift
first=$(grep -c "^=== $p exit" "$L" 2>/dev/null)
echo "=== $p start (LD_LIBRARY_PATH=$LD_LIBRARY_PATH)" >> "$L"
# 8.img: keymint@3.0-service.mitee 先 LD_PRELOAD 一批 /vendor/lib64 的新版
# keymaster/keymint 库。因为 LD_LIBRARY_PATH=/system/lib64:/vendor/lib64 时链接器
# 先拿 /system/lib64 的旧 libkeymaster_messages.so（没有
# keymaster::GenerateCsrV2Request 的 vtable），直接 CANNOT LINK、exit 1。
# preload 的库按名字顶掉后面的同名 DT_NEEDED；libbinder 仍走 /system/lib64 的
# 旧版（addService=3，跟旧 servicemanager 对得上）。
case "$p" in
    *keymint@3.0-service.mitee)
        V=/vendor/lib64
        LD_PRELOAD=$V/libkeymaster_messages.so:$V/libkeymaster_portable.so:$V/libkeymint.so:$V/libkeymint_support.so:$V/lib_android_keymaster_keymint_utils.so:$V/android.hardware.security.keymint-V3-ndk.so:$V/libcrypto.so:$V/libpuresoftkeymasterdevice.so:/system/lib64/libdash_libcxx_compat.so "$p" "$@" >> "$L" 2>&1
        ;;
    *)
        LD_PRELOAD=/system/lib64/libdash_libcxx_compat.so "$p" "$@" >> "$L" 2>&1
        ;;
esac
rc=$?
echo "=== $p exit $rc" >> "$L"
if [ "$first" = "0" ]; then
    echo "<6>skyward-hal: $p ended $rc" > "$K"
    tail -n 40 "$L" | while IFS= read -r line; do
        echo "<6>skyward-hal: $line" > "$K"
    done
fi
exit $rc
