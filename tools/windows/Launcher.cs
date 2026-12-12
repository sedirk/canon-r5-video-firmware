// SPDX-License-Identifier: GPL-3.0-or-later
// Windows .NET Framework 4.x. The browser, not this launcher, handles the user's ROM.
using System;
using System.Collections.Generic;
using System.ComponentModel;
using System.Diagnostics;
using System.IO;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Security.Cryptography;
using System.Text;
using System.Windows.Forms;
using Microsoft.Win32.SafeHandles;

internal static class Launcher
{
    const string Page = "Canon-R5-221-Video-Patcher.html";

    static string Digest(Stream input)
    {
        using (var sha = SHA256.Create())
            return BitConverter.ToString(sha.ComputeHash(input)).Replace("-", "").ToLowerInvariant();
    }

    // Open each path component itself, without following a junction or symbolic link.
    // Keep directory handles open without delete sharing until the browser is invoked.
    [DllImport("kernel32.dll", CharSet = CharSet.Unicode, SetLastError = true)]
    static extern SafeFileHandle CreateFile(string path, uint access, uint share, IntPtr security,
                                           uint disposition, uint flags, IntPtr template);
    [StructLayout(LayoutKind.Sequential)]
    struct TagInfo { public FileAttributes Attributes; public uint Tag; }
    [DllImport("kernel32.dll", SetLastError = true)]
    static extern bool GetFileInformationByHandleEx(SafeFileHandle file, int kind, out TagInfo info, uint size);

    static SafeFileHandle Open(string path, bool directory)
    {
        const uint OpenReparsePoint = 0x00200000, BackupSemantics = 0x02000000;
        var handle = CreateFile(path, directory ? 0u : 0x80000000u, directory ? 3u : 1u,
            IntPtr.Zero, 3, OpenReparsePoint | BackupSemantics, IntPtr.Zero);
        if (handle.IsInvalid) throw new Win32Exception();
        try {
            TagInfo tag;
            if (!GetFileInformationByHandleEx(handle, 9, out tag, 8)) throw new Win32Exception();
            if ((tag.Attributes & FileAttributes.ReparsePoint) != 0 ||
                ((tag.Attributes & FileAttributes.Directory) != 0) != directory)
                throw new IOException("Unsafe cache path. No link or junction is allowed.");
            return handle;
        } catch { handle.Dispose(); throw; }
    }

    internal static void ShowPage(string local, byte[] html, string hash, Action<string> show)
    {
        if (String.IsNullOrEmpty(local) || local.Length < 3 || local[1] != ':' || local[2] != '\\' ||
            new DriveInfo(local.Substring(0, 3)).DriveType != DriveType.Fixed)
            throw new IOException("A local application data folder is required.");
        string path = local.Substring(0, 3);
        var held = new Stack<SafeFileHandle>();
        try {
            foreach (string part in Path.GetFullPath(local).Substring(3).Split(new[]{'\\'}, StringSplitOptions.RemoveEmptyEntries)) {
                path = Path.Combine(path, part);
                held.Push(Open(path, true));
            }
            foreach (string part in new[]{"CanonR5Video", hash}) {
                path = Path.Combine(path, part);
                if (!Directory.Exists(path)) Directory.CreateDirectory(path);
                held.Push(Open(path, true));
            }
            path = Path.Combine(path, Page);
            if (!File.Exists(path)) {
                using (var output = new FileStream(path, FileMode.CreateNew, FileAccess.Write, FileShare.None))
                    output.Write(html, 0, html.Length);
            }
            using (var file = new FileStream(Open(path, false), FileAccess.Read)) {
                if (file.Length != html.Length || Digest(file) != hash)
                    throw new IOException("The existing HTML file differs. It was not overwritten.");
                show(path);
            }
        } finally {
            while (held.Count != 0) held.Pop().Dispose();
        }
    }

    [STAThread]
    public static int Main(string[] args)
    {
        bool verifyOnly = args.Length == 1 && args[0] == "--verify-only";
        if (!verifyOnly && args.Length != 0) return 2;
        try {
            byte[] html;
            string hash;
            using (Stream resource = Assembly.GetExecutingAssembly().GetManifestResourceStream(Page)) {
                if (resource == null) throw new InvalidDataException("The embedded HTML page is missing.");
                hash = Digest(resource);
                resource.Position = 0;
                using (var reader = new BinaryReader(resource))
                    html = reader.ReadBytes(checked((int)resource.Length));
            }
            string text = new UTF8Encoding(false, true).GetString(html);
            if (!text.StartsWith("<!doctype html>", StringComparison.OrdinalIgnoreCase) ||
                !text.TrimEnd().EndsWith("</html>", StringComparison.OrdinalIgnoreCase) ||
                !text.Contains("async function buildImage(input)") || text.Contains("/*__EOS_ENGINE__*/"))
                throw new InvalidDataException("The embedded HTML is not a complete release page.");
            if (!verifyOnly) {
                var local = Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData,
                    Environment.SpecialFolderOption.DoNotVerify);
                ShowPage(local, html, hash, path => Process.Start(new ProcessStartInfo(
                    new Uri(path).AbsoluteUri) { UseShellExecute = true, Verb = "open" }));
            }
            return 0;
        } catch (Exception error) {
            if (!verifyOnly)
                MessageBox.Show("无法打开离线工具。可直接使用发行版 HTML 文件。\n" +
                    "Could not open the offline tool. You can use the release HTML directly.\n\n" +
                    error.Message, "R5 Video", MessageBoxButtons.OK, MessageBoxIcon.Error);
            return 1;
        }
    }
}
