// Standalone Windows GUI entry point: the running process is Freedom Forge.exe,
// not powershell.exe. PowerShell is used briefly to build this host on first run.
using System;
using System.IO;
using System.Windows.Forms;
using Microsoft.Web.WebView2.Core;

[assembly:System.Reflection.AssemblyTitle("Freedom Forge")]
[assembly:System.Reflection.AssemblyProduct("Freedom Forge")]
[assembly:System.Reflection.AssemblyDescription("Ringside Forge desktop workshop")]

public static class ForgeDesktopHost {
    private static bool LaunchForge() {
        string dir=Path.GetDirectoryName(Path.GetFullPath(Application.ExecutablePath));
        for(int i=0;i<3&&dir!=null;i++,dir=Path.GetDirectoryName(dir)) {
            string bat=Path.Combine(dir,"START_FORGE.bat");
            if(!File.Exists(bat))continue;
            var info=new System.Diagnostics.ProcessStartInfo(bat);
            info.WorkingDirectory=dir;info.UseShellExecute=true;
            info.WindowStyle=System.Diagnostics.ProcessWindowStyle.Minimized;
            System.Diagnostics.Process.Start(info);
            return true;
        }
        return false;
    }
    [STAThread]
    public static int Main(string[] args) {
        try {
            // Started directly (double-click, taskbar pin, shortcut): hand off to
            // the normal launcher, which starts the backend and then reopens
            // this program with its URL, storage path and Forge root.
            if(args.Length==0&&LaunchForge())return 0;
            if(args.Length!=3)throw new ArgumentException("Expected URL, storage path, and Forge root.");
            string root=Path.GetFullPath(args[2]);
            string runtimeRoot=Path.Combine(root,"runtime","webview2");
            string runtime=null;
            if(Directory.Exists(runtimeRoot)) {
                string[] binaries=Directory.GetFiles(runtimeRoot,"msedgewebview2.exe",SearchOption.AllDirectories);
                if(binaries.Length>0)runtime=Path.GetDirectoryName(binaries[0]);
            }
            CoreWebView2Environment.SetLoaderDllFolderPath(Path.Combine(AppDomain.CurrentDomain.BaseDirectory,"win-x64"));
            Application.EnableVisualStyles();
            Application.SetCompatibleTextRenderingDefault(false);
            ForgeWindow window=new ForgeWindow(args[0],args[1],runtime,root);
            Application.Run(window);
            return ForgeWindow.ExitCode;
        } catch(Exception error) {
            try {
                File.WriteAllText(Path.Combine(Path.GetTempPath(),"Freedom_Forge_Desktop_Error.txt"),error.ToString());
                MessageBox.Show("Freedom Forge could not open its desktop window.\n\n"+error.Message+
                    "\n\nSee %TEMP%\\Freedom_Forge_Desktop_Error.txt for details.",
                    "Freedom Forge",MessageBoxButtons.OK,MessageBoxIcon.Error);
            } catch { }
            return 1;
        }
    }
}
