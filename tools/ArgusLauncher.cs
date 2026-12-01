// Small Windows bootstrap: start Python directly, never PowerShell.
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.ComponentModel;
using System.Runtime.InteropServices;
using System.Windows.Forms;

internal static class ArgusLauncher
{
    // Windows closes camera/speech descendants when the Python app exits,
    // including when it is closed while a daemon worker is still active.
    private sealed class ChildJob : IDisposable
    {
        [StructLayout(LayoutKind.Sequential)]
        private struct BasicLimits
        {
            public long ProcessTime, JobTime;
            public uint Flags;
            public UIntPtr MinimumWorkingSet, MaximumWorkingSet;
            public uint ActiveProcesses;
            public UIntPtr Affinity;
            public uint Priority, Scheduling;
        }

        [StructLayout(LayoutKind.Sequential)]
        private struct IoCounters
        {
            public ulong ReadOperations, WriteOperations, OtherOperations;
            public ulong ReadBytes, WriteBytes, OtherBytes;
        }

        [StructLayout(LayoutKind.Sequential)]
        private struct ExtendedLimits
        {
            public BasicLimits Basic;
            public IoCounters Io;
            public UIntPtr ProcessMemory, JobMemory, PeakProcessMemory, PeakJobMemory;
        }

        [DllImport("kernel32.dll", SetLastError = true)]
        private static extern IntPtr CreateJobObject(IntPtr attributes, string name);
        [DllImport("kernel32.dll", SetLastError = true)]
        private static extern bool SetInformationJobObject(IntPtr job, int type, ref ExtendedLimits information, uint size);
        [DllImport("kernel32.dll", SetLastError = true)]
        private static extern bool AssignProcessToJobObject(IntPtr job, IntPtr process);
        [DllImport("kernel32.dll")]
        private static extern bool CloseHandle(IntPtr handle);

        private IntPtr handle;

        public ChildJob()
        {
            handle = CreateJobObject(IntPtr.Zero, null);
            if (handle == IntPtr.Zero) throw new Win32Exception();
            ExtendedLimits limits = new ExtendedLimits();
            limits.Basic.Flags = 0x2000; // JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
            if (!SetInformationJobObject(handle, 9, ref limits, (uint)Marshal.SizeOf(typeof(ExtendedLimits))))
            {
                int error = Marshal.GetLastWin32Error();
                Dispose();
                throw new Win32Exception(error);
            }
        }

        public void Add(Process process)
        {
            if (!AssignProcessToJobObject(handle, process.Handle))
            {
                int error = Marshal.GetLastWin32Error();
                if (!process.HasExited) process.Kill();
                throw new Win32Exception(error);
            }
        }

        public void Dispose()
        {
            if (handle != IntPtr.Zero) CloseHandle(handle);
            handle = IntPtr.Zero;
        }
    }

    private static string Quote(string value)
    {
        return "\"" + value.Replace("\"", "\\\"") + "\"";
    }

    private static bool SupportsArgus(string executable)
    {
        if (!File.Exists(executable)) return false;
        try
        {
            // Check the interpreter we will actually launch, including the
            // packages used later by chat, camera capture, and the GUI.
            var probe = new ProcessStartInfo(executable,
                "-B -c \"import sys; assert sys.version_info >= (3, 10); import groq, numpy, cv2, tkinter\"");
            probe.UseShellExecute = false;
            probe.CreateNoWindow = true;
            probe.RedirectStandardOutput = true;
            probe.RedirectStandardError = true;
            using (Process python = Process.Start(probe))
            {
                python.BeginOutputReadLine();
                python.BeginErrorReadLine();
                if (!python.WaitForExit(10000))
                {
                    python.Kill();
                    python.WaitForExit();
                    return false;
                }
                return python.ExitCode == 0;
            }
        }
        catch (Exception) { return false; }
    }

    private static string FindPython()
    {
        var candidates = new List<string>();
        string configured = Environment.GetEnvironmentVariable("ARGUS_PYTHON");
        if (!String.IsNullOrWhiteSpace(configured))
            candidates.Add(configured);
        string installs = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "Programs", "Python");
        if (Directory.Exists(installs))
        {
            string[] versions = Directory.GetDirectories(installs, "Python*");
            Array.Sort(versions, StringComparer.OrdinalIgnoreCase);
            Array.Reverse(versions);
            foreach (string version in versions)
                candidates.Add(Path.Combine(version, "python.exe"));
        }
        foreach (string entry in (Environment.GetEnvironmentVariable("PATH") ?? "").Split(Path.PathSeparator))
        {
            string directory = entry.Trim().Trim('"');
            if (directory.Length > 0 && directory.IndexOf("WindowsApps", StringComparison.OrdinalIgnoreCase) < 0)
                candidates.Add(Path.Combine(directory, "python.exe"));
        }
        var checkedPaths = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        foreach (string candidate in candidates)
            if (checkedPaths.Add(candidate) && SupportsArgus(candidate)) return candidate;
        throw new FileNotFoundException("ARGUS needs Python 3.10 or newer with groq, numpy, opencv-python and tkinter. Install the project's requirements using Python 3.12, then retry.");
    }

    [STAThread]
    private static int Main(string[] args)
    {
        string root = AppDomain.CurrentDomain.BaseDirectory;
        bool silent = Array.IndexOf(args, "--no-browser") >= 0;
        try
        {
            string script = Path.Combine(root, "start_argus.py");
            if (!File.Exists(script))
                throw new FileNotFoundException("Keep ARGUS.exe inside the PROJECT_ARGUS folder, beside start_argus.py.");
            var arguments = new List<string>();
            arguments.Add("-B");
            arguments.Add(Quote(script));
            foreach (string arg in args) arguments.Add(Quote(arg));
            var start = new ProcessStartInfo(FindPython(), String.Join(" ", arguments.ToArray()));
            start.WorkingDirectory = root;
            start.UseShellExecute = false;
            start.CreateNoWindow = true;
            start.RedirectStandardOutput = true;
            start.EnvironmentVariables["ARGUS_BROWSER_VIA_LAUNCHER"] = "1";
            using (ChildJob job = new ChildJob())
            using (Process python = Process.Start(start))
            {
                job.Add(python);
                python.OutputDataReceived += delegate(object sender, DataReceivedEventArgs output)
                {
                    if (output.Data == "ARGUS_OPEN_BROWSER")
                    {
                        // This process is outside the child job: the browser
                        // must remain open when ARGUS exits.
                        try { Process.Start("http://127.0.0.1:8765"); }
                        catch (Exception)
                        {
                            if (!silent) MessageBox.Show("Open http://127.0.0.1:8765 in your browser.", "ARGUS");
                        }
                    }
                };
                python.BeginOutputReadLine();
                // Wait for Python itself first. Descendants may still hold
                // its output pipe, so close their job before draining output.
                while (!python.WaitForExit(Int32.MaxValue)) { }
                job.Dispose();
                python.WaitForExit();
                if (python.ExitCode != 0)
                    throw new Exception("ARGUS could not start. Details are saved in:\n" + Path.Combine(root, ".dist", "argus.log"));
            }
            return 0;
        }
        catch (Exception error)
        {
            Directory.CreateDirectory(Path.Combine(root, ".dist"));
            File.AppendAllText(Path.Combine(root, ".dist", "launcher.log"), DateTime.Now.ToString("s") + " " + error.ToString() + Environment.NewLine);
            if (!silent) MessageBox.Show(error.Message, "ARGUS", MessageBoxButtons.OK, MessageBoxIcon.Error);
            return 1;
        }
    }
}
