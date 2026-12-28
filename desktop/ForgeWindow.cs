using System;
using System.Drawing;
using System.Collections.Generic;
using System.Linq;
using System.Text.RegularExpressions;
using System.IO;
using System.Runtime.InteropServices;
using System.Globalization;
using System.Diagnostics;
using System.Threading.Tasks;
using System.Windows.Forms;
using Microsoft.Web.WebView2.Core;
using Microsoft.Web.WebView2.WinForms;

public sealed class ForgeWindow : Form
{
    private sealed class ResizeCoverPanel : Panel
    {
        public ResizeCoverPanel()
        {
            SetStyle(ControlStyles.UserPaint|ControlStyles.AllPaintingInWmPaint|
                ControlStyles.OptimizedDoubleBuffer|ControlStyles.ResizeRedraw,true);
        }
    }
    [DllImport("shell32.dll", CharSet=CharSet.Unicode)]
    private static extern int SetCurrentProcessExplicitAppUserModelID(string appId);
    // Native taskbar metadata for a WebView2 form hosted by PowerShell.
    // A process-level AppUserModelID alone is not enough: without explicit
    // window relaunch properties, Windows can pin powershell.exe instead.
    // Set the app ID LAST, after the executable, label, and icon properties.
    private static readonly Guid AppUserModelPropertyGuid = new Guid("9F4C2855-9F79-4B39-A8D0-E1D42DE1D5F3");
    private const string ForgeAppUserModelId = "FreedomForge.Desktop.2"; // ".2": the old ID has a blank icon cached by Windows
    [StructLayout(LayoutKind.Sequential, Pack=4)]
    private struct AppPropertyKey {
        public Guid FormatId;
        public uint PropertyId;
        public AppPropertyKey(uint id) {FormatId=AppUserModelPropertyGuid;PropertyId=id;}
    }
    [StructLayout(LayoutKind.Explicit, Size=24)]
    private struct AppPropVariant {
        [FieldOffset(0)] public ushort VariantType;
        [FieldOffset(8)] public IntPtr StringValue;
    }
    [ComImport, Guid("886D8EEB-8CF2-4446-8D02-CDBA1DBDCF99"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    private interface IAppPropertyStore {
        [PreserveSig] int GetCount(out uint count);
        [PreserveSig] int GetAt(uint index, out AppPropertyKey key);
        [PreserveSig] int GetValue(ref AppPropertyKey key, out AppPropVariant value);
        [PreserveSig] int SetValue(ref AppPropertyKey key, ref AppPropVariant value);
        [PreserveSig] int Commit();
    }
    [DllImport("shell32.dll", PreserveSig=true)]
    private static extern int SHGetPropertyStoreForWindow(IntPtr hwnd, ref Guid iid,
        [Out, MarshalAs(UnmanagedType.Interface)] out IAppPropertyStore store);
    [DllImport("ole32.dll", PreserveSig=true)]
    private static extern int PropVariantClear(ref AppPropVariant value);
    private static void SetWindowAppProperty(IAppPropertyStore store, uint id, string content) {
        var key=new AppPropertyKey(id);
        var value=new AppPropVariant();
        value.VariantType=31; // VT_LPWSTR
        value.StringValue=Marshal.StringToCoTaskMemUni(content);
        try {
            int hr=store.SetValue(ref key, ref value);
            if(hr<0)Marshal.ThrowExceptionForHR(hr);
        } finally {PropVariantClear(ref value);}
    }
    private static string ReadWindowAppProperty(IAppPropertyStore store,uint id) {
        var key=new AppPropertyKey(id);
        AppPropVariant value;
        int hr=store.GetValue(ref key,out value);
        if(hr<0)Marshal.ThrowExceptionForHR(hr);
        try {
            return value.VariantType==31&&value.StringValue!=IntPtr.Zero
                ?Marshal.PtrToStringUni(value.StringValue):null;
        } finally {PropVariantClear(ref value);}
    }
    private void RegisterForgeTaskbarIdentity() {
        // Never change other processes' windows or installed taskbar shortcuts.
        // Windows associates this Forge window with our portable GUI launcher.
        if(!TopLevel||String.IsNullOrEmpty(forgeRoot))return;
        string launcher=Path.Combine(forgeRoot,"Freedom Forge.exe");
        if(!File.Exists(launcher)){Trace("Taskbar identity skipped: Forge launcher not found.");return;}
        IAppPropertyStore store=null;
        try {
            Guid iid=typeof(IAppPropertyStore).GUID;
            int hr=SHGetPropertyStoreForWindow(Handle,ref iid,out store);
            if(hr<0)Marshal.ThrowExceptionForHR(hr);
            if(store==null)throw new InvalidOperationException("Window property store unavailable.");
            // Keep the relaunch command pointed at the exact portable app,
            // so taskbar pinning never reopens a Windows PowerShell console.
            SetWindowAppProperty(store,2,"\""+launcher+"\"");
            SetWindowAppProperty(store,4,"Freedom Forge");
            // No RelaunchIconResource: when set, the taskbar shows that instead of
            // the window's own icon, and it resolved to a blank page. The
            // window icon (sent with WM_SETICON) is used for the button instead.
            SetWindowAppProperty(store,5,ForgeAppUserModelId);
            hr=store.Commit();
            if(hr<0)Marshal.ThrowExceptionForHR(hr);
            // Verify the window actually stores the Forge identity rather than
            // incorrectly logging a successful pinning configuration.
            if(ReadWindowAppProperty(store,5)!=ForgeAppUserModelId ||
               ReadWindowAppProperty(store,2)!=("\""+launcher+"\""))
                throw new InvalidOperationException("Taskbar property store did not retain Forge relaunch details.");
            Trace("Taskbar identity verified: Freedom Forge.exe relaunch target.");
        }catch(Exception ex){Trace("Taskbar identity could not be registered: "+ex.Message);}
        finally {
            if(store!=null)try{Marshal.ReleaseComObject(store);}
                catch(Exception ex){Trace("Taskbar property store cleanup: "+ex.Message);}
        }
    }
    [DllImport("dwmapi.dll")]
    private static extern int DwmFlush();
    [DllImport("dwmapi.dll", PreserveSig=true)]
    private static extern int DwmSetWindowAttribute(IntPtr hwnd, uint attribute, ref int value, uint size);
    private void StyleNativeWindowBorder() {
        if(!IsHandleCreated)return;
        // DWM draws an unwanted light strip over FormBorderStyle.None windows
        // when we retain the standard resize frame. Match the orange Forge
        // frame bar so the OS border cannot show a different colour.
        try {
            int dark=1;DwmSetWindowAttribute(Handle,20,ref dark,4);
            int border=ColorTranslator.ToWin32(FrameBarColor);
            DwmSetWindowAttribute(Handle,34,ref border,4); // DWMWA_BORDER_COLOR
            DwmSetWindowAttribute(Handle,35,ref border,4); // DWMWA_CAPTION_COLOR
            int corner=1;DwmSetWindowAttribute(Handle,33,ref corner,4); // DWMWA_WINDOW_CORNER_PREFERENCE (DO_NOTROUND)
            // Forge draws its own minimize/restore swipe; Windows' zoom to
            // the taskbar showed the WebView redrawing.
            int noTransitions=1;DwmSetWindowAttribute(Handle,3,ref noTransitions,4); // DWMWA_TRANSITIONS_FORCEDISABLED
        }catch(Exception ex){Trace("Optional DWM styling unavailable: "+ex.Message);}
    }
    [DllImport("user32.dll",EntryPoint="SendMessageW")]
    private static extern IntPtr SendIconMessage(IntPtr hWnd,int msg,IntPtr wParam,IntPtr lParam);
    private Icon forgeIconLarge,forgeIconSmall;
    // Borderless WinForms windows do not reliably hand their icon to Windows,
    // which leaves a blank taskbar button. Send both sizes explicitly.
    private void ApplyForgeWindowIcon() {
        try {
            string root=String.IsNullOrEmpty(forgeRoot)?AppDomain.CurrentDomain.BaseDirectory:forgeRoot;
            string iconPath=Path.Combine(root,"resources","forge.ico");
            if(!File.Exists(iconPath))return;
            if(forgeIconLarge==null)forgeIconLarge=new Icon(iconPath,new Size(32,32));
            if(forgeIconSmall==null)forgeIconSmall=new Icon(iconPath,new Size(16,16));
            SendIconMessage(Handle,0x0080,(IntPtr)1,forgeIconLarge.Handle); // WM_SETICON, ICON_BIG
            SendIconMessage(Handle,0x0080,(IntPtr)0,forgeIconSmall.Handle); // WM_SETICON, ICON_SMALL
        }catch(Exception ex){Trace("Window icon could not be applied: "+ex.Message);}
    }
    protected override void OnHandleCreated(EventArgs e) {
        base.OnHandleCreated(e);
        if(TopLevel)ApplyForgeWindowIcon();
        if(TopLevel && !String.IsNullOrEmpty(forgeRoot)) {
            RegisterForgeTaskbarIdentity();
            StyleNativeWindowBorder();
        }
    }
    // Windows PowerShell 5.1 compiles this source using a legacy C# compiler.
    // Keep the native host at C# 5 syntax: no ?. null-conditional operators.
    private readonly WebView2 view;
    private readonly string appUrl, storage, runtime, forgeRoot;
    private bool initialized, allowClose, checkingClose, openedDefaultSidebar;
    private string workshopKey;
    private static ForgeWindow mainWindow;
    // Exiting from the global Tools toolbar shuts down every Forge window.
    // Keep this separate from the normal per-editor close flow.
    private static bool exitingAllWindows;
    // Share the exact WebView2 environment that successfully opened the main
    // window. A second environment aimed at the same browser-data directory can
    // fail while another window is already using the browser process.
    private static CoreWebView2Environment sharedEnvironment;
    // Do not expose a workshop window until WebView2 and its page are ready.
    // Accessed through other ForgeWindow instances by snap-layout code.
    // Forms inherit MarshalByRefObject; value-type instance fields accessed
    // through a different instance trigger CS1690 under Windows PowerShell
    // Add-Type, whose default behavior treats warnings as compilation errors.
    // Properties avoid that compiler warning without relaxing diagnostics.
    private static readonly Dictionary<string,ForgeWindow> workshops = new Dictionary<string,ForgeWindow>();
    // Each floating Form remains top-level: visual attachment uses edge nodes.
    // Snap nodes form a grid of every pixel, so attached panes line up exactly
    // instead of jumping between coarse node steps.
    private const int NodeGrid = 1;
    // Older v1 layout rows recorded node offsets in 50px steps. Convert them
    // to the per-pixel grid when such a saved layout is restored.
    private const int LegacyNodeGrid = 50;
    private const int FloatingWindowInset = 7;
    // Resize grips fill exactly the window frame band, so they never cover
    // any editor content. The band is the app's orange chrome bar.
    private const int ResizeGripThickness = FloatingWindowInset;
    private static readonly Color FrameBarColor = Color.FromArgb(255,151,43);
    private const int WorkshopOpeningClearance = 48;
    // Keep snapped forms directly adjacent with a stable, zero-gap layout.
    private const int SnapGap = 0;
    private const int UnsnapOffset = 24;
    private const int SnapReach = 55;
    // Node sets on unequal windows do not necessarily have identical axes.
    // A nearby edge can translate up to this much to line the two nodes up.
    private const int NodeAlignmentReach = 90;
    // A previous attachment cannot immediately capture the window again.
    private const int DetachClearance = 145;
    // Sliding along an attached edge never crosses the old 145px edge-gap
    // clearance. Re-arm the preview after a deliberate 50px drag. This is a
    // drag threshold only; the snap-node grid itself is one pixel.
    private const int ReattachDragDistance = 50;
    private Rectangle dragStartBounds;
    // User-created title-bar dragging is handled within Forge instead of
    // asking Explorer to move a caption. This prevents Aero Shake from
    // minimizing unrelated windows without touching Windows-wide settings.
    // Resizing is delegated to Windows' native sizing loop on every edge;
    // WM_SIZING still applies every Forge constraint and coordinates the
    // snap group, so DWM can composite the gesture smoothly.
    private bool manualWindowDrag, nativeResizeActive, nativeWindowMoveActive;
    private const int WM_GETMINMAXINFO = 0x0024;
    // The release number shown in the Tools toolbar title, read from the
    // page's version tag so there is only one place to update it.
    private string ForgeVersion(){
        try{
            string page=Path.Combine(forgeRoot??"","web","index.html");
            if(!File.Exists(page))return "";
            var m=System.Text.RegularExpressions.Regex.Match(File.ReadAllText(page),"class=\"version\">([^<]+)<");
            return m.Success?m.Groups[1].Value.Trim():"";
        }catch(Exception){return "";}
    }
    [StructLayout(LayoutKind.Sequential)]
    private struct NativeMinMaxInfo { public Point Reserved, MaxSize, MaxPosition, MinTrackSize, MaxTrackSize; }
    // Forge-owned resize gesture state. Windows' sizing loop is never
    // started; the grip captures the mouse and Forge streams the size.
    private bool forgeResizeActive;
    private int forgeResizeEdge;
    private Rectangle forgeResizeStartBounds;
    // While an edge is dragged the window keeps its size and an orange
    // outline (same look as the snap preview) shows where it will end up.
    // The real resize happens once, on release.
    private Rectangle forgeResizeTarget;
    private static LayeredOverlay resizeGhost;
    private static Bitmap resizeGhostBuffer;
    // Orange preview of the released size, drawn like the snap preview
    // (20% fill, solid border) on a flicker-free layered overlay.
    private const int GrowFade=240;
    // Fade width for a grow of this many pixels: thin for small grows, up
    // to GrowFade for big ones.
    private static int GrowFadeFor(int grow){return Math.Max(8,Math.Min(GrowFade,grow));}
    // Solid orange over the growth area, softening into the window over
    // GrowFade px toward the side that is not moving. Used for the drag
    // preview and the release glide so both look the same.
    private static void FillGrowBlock(Graphics g,Rectangle block,int edge,int fadeWidth)
    {
        Color solid=Color.FromArgb(255,255,151,43),clear=Color.FromArgb(0,255,151,43);
        using(SolidBrush orange=new SolidBrush(solid))g.FillRectangle(orange,block);
        Rectangle fade;System.Drawing.Drawing2D.LinearGradientMode mode;bool solidFirst;
        if(edge==WMSZ_LEFT){fade=new Rectangle(block.Right,block.Top,fadeWidth,block.Height);mode=System.Drawing.Drawing2D.LinearGradientMode.Horizontal;solidFirst=true;}
        else if(edge==WMSZ_TOP){fade=new Rectangle(block.Left,block.Bottom,block.Width,fadeWidth);mode=System.Drawing.Drawing2D.LinearGradientMode.Vertical;solidFirst=true;}
        else if(edge==WMSZ_BOTTOM){fade=new Rectangle(block.Left,block.Top-fadeWidth,block.Width,fadeWidth);mode=System.Drawing.Drawing2D.LinearGradientMode.Vertical;solidFirst=false;}
        else{fade=new Rectangle(block.Left-fadeWidth,block.Top,fadeWidth,block.Height);mode=System.Drawing.Drawing2D.LinearGradientMode.Horizontal;solidFirst=false;}
        if(fade.Width<=0||fade.Height<=0)return;
        Rectangle brushRect=Rectangle.Inflate(fade,1,1);
        using(var brush=new System.Drawing.Drawing2D.LinearGradientBrush(brushRect,solidFirst?solid:clear,solidFirst?clear:solid,mode)){
            // Mostly orange deep into the window (the content is properly
            // washed out), easing off only toward the far end of the band.
            var blend=new System.Drawing.Drawing2D.Blend(17);
            for(int i=0;i<=16;i++){
                float x=i/16f;
                // Distance from the clear end as seen from the solid side.
                float d=solidFirst?1-x:x;
                // Strong near the solid side, but easing to zero with no slope
                // at the clear end so there is no visible line where it stops.
                float s=d*d*(3-2*d);
                float f=(float)Math.Pow(s,0.7);
                blend.Positions[i]=x;blend.Factors[i]=solidFirst?1-f:f;
            }
            brush.Blend=blend;
            g.FillRectangle(brush,fade);
        }
    }
    // Drag preview. Growing: solid orange over the area the window will
    // take, fading into the window. Shrinking: the outline, as before.
    private static void ShowResizeGhost(Rectangle at,Rectangle current,int edge,int strip)
    {
        bool grow=at.Width>current.Width||at.Height>current.Height;
        if(!grow){ShowResizeGhost(at);return;}
        if(resizeGhost==null||resizeGhost.IsDisposed)resizeGhost=new LayeredOverlay();
        if(resizeGhostBuffer==null||resizeGhostBuffer.Width!=at.Width||resizeGhostBuffer.Height!=at.Height){
            if(resizeGhostBuffer!=null)resizeGhostBuffer.Dispose();
            resizeGhostBuffer=new Bitmap(Math.Max(1,at.Width),Math.Max(1,at.Height),System.Drawing.Imaging.PixelFormat.Format32bppPArgb);
        }
        Rectangle block;
        // The solid part also covers the window's own edge band (outer bar,
        // corner triangle) so nothing of the old edge shows through.
        if(edge==WMSZ_LEFT)block=new Rectangle(0,0,current.Left-at.Left+strip,at.Height);
        else if(edge==WMSZ_TOP)block=new Rectangle(0,0,at.Width,current.Top-at.Top+strip);
        else if(edge==WMSZ_BOTTOM)block=new Rectangle(0,current.Bottom-at.Top-strip,at.Width,at.Bottom-current.Bottom+strip);
        else block=new Rectangle(current.Right-at.Left-strip,0,at.Right-current.Right+strip,at.Height);
        using(Graphics g=Graphics.FromImage(resizeGhostBuffer)){
            g.CompositingMode=System.Drawing.Drawing2D.CompositingMode.SourceCopy;
            g.Clear(Color.Transparent);
            g.CompositingMode=System.Drawing.Drawing2D.CompositingMode.SourceOver;
            FillGrowBlock(g,block,edge,GrowFadeFor(edge==WMSZ_LEFT?current.Left-at.Left:edge==WMSZ_TOP?current.Top-at.Top:
                edge==WMSZ_BOTTOM?at.Bottom-current.Bottom:at.Right-current.Right));
        }
        resizeGhost.Present(resizeGhostBuffer,at.Location);
    }
    private static void ShowResizeGhost(Rectangle at)
    {
        if(resizeGhost==null||resizeGhost.IsDisposed)resizeGhost=new LayeredOverlay();
        if(resizeGhostBuffer==null||resizeGhostBuffer.Width!=at.Width||resizeGhostBuffer.Height!=at.Height){
            if(resizeGhostBuffer!=null)resizeGhostBuffer.Dispose();
            resizeGhostBuffer=new Bitmap(Math.Max(1,at.Width),Math.Max(1,at.Height),System.Drawing.Imaging.PixelFormat.Format32bppPArgb);
        }
        using(Graphics g=Graphics.FromImage(resizeGhostBuffer)){
            g.CompositingMode=System.Drawing.Drawing2D.CompositingMode.SourceCopy;
            using(SolidBrush fill=new SolidBrush(Color.FromArgb(51,255,151,43)))g.FillRectangle(fill,0,0,at.Width,at.Height);
            g.CompositingMode=System.Drawing.Drawing2D.CompositingMode.SourceOver;
            using(Pen border=new Pen(Color.FromArgb(230,255,172,68),5))
                g.DrawRectangle(border,2,2,Math.Max(0,at.Width-5),Math.Max(0,at.Height-5));
        }
        resizeGhost.Present(resizeGhostBuffer,at.Location);
    }
    private static void HideResizeGhost(){if(resizeGhost!=null&&!resizeGhost.IsDisposed)resizeGhost.HideOverlay();}
    private Point forgeResizeStartCursor;
    private Color resizeSavedBackColor;
    private readonly List<Panel> forgeResizeGrips=new List<Panel>();
    private ForgeWindow manualDragRoot;
    private Dictionary<ForgeWindow,Rectangle> manualDragGroupLocations;
    private Point manualDragCursorStart;
    private Rectangle manualDragWindowStart;
    private string detachedFrom { get; set; }
    private bool clearedOldAnchor { get; set; }
    private static SnapGhost snapGhost;
    [DllImport("user32.dll")]
    private static extern IntPtr GetForegroundWindow();
    private sealed class SnapGhost : Form {
        protected override bool ShowWithoutActivation {get {return true;}}
        protected override CreateParams CreateParams {
            get {CreateParams cp=base.CreateParams;
                 cp.ExStyle|=0x00000020|0x00000080|0x08000000;return cp;}
        }
        public SnapGhost(){
            FormBorderStyle=FormBorderStyle.None;ShowInTaskbar=false;
            StartPosition=FormStartPosition.Manual;TopMost=true;
            BackColor=Color.FromArgb(255,151,43);Opacity=0.20;
            Enabled=false;
        }
        protected override void OnPaint(PaintEventArgs e){
            base.OnPaint(e);
            using(Pen border=new Pen(Color.FromArgb(255,172,68),5)){
                e.Graphics.DrawRectangle(border,2,2,Math.Max(0,Width-5),Math.Max(0,Height-5));
            }
        }
    }
    private static void ShowSnapGhost(SnapCandidate candidate,Size movingSize){
        if(candidate==null){HideSnapGhost();return;}
        if(snapGhost==null||snapGhost.IsDisposed)snapGhost=new SnapGhost();
        Size previewSize=candidate.Size.Width>0&&candidate.Size.Height>0?candidate.Size:movingSize;
        snapGhost.Bounds=new Rectangle(candidate.Position,previewSize);
        if(!snapGhost.Visible)snapGhost.Show();
        ShowSnapNodes(candidate);
    }
    private static void HideSnapGhost(){
        if(snapGhost!=null&&!snapGhost.IsDisposed&&snapGhost.Visible)snapGhost.Hide();
        HideSnapNodes();
    }
    // Snap nodes are drawn in their own topmost, click-through overlay so
    // overlapping windows can never cover the preview dots.
    private sealed class SnapNodeOverlay : Form {
        protected override bool ShowWithoutActivation {get {return true;}}
        protected override CreateParams CreateParams {
            get {CreateParams cp=base.CreateParams;
                 cp.ExStyle|=0x00000020|0x00000080|0x08000000;return cp;}
        }
        public readonly List<Point> Nodes=new List<Point>();
        public SnapNodeOverlay(){
            FormBorderStyle=FormBorderStyle.None;ShowInTaskbar=false;
            StartPosition=FormStartPosition.Manual;TopMost=true;
            BackColor=Color.Fuchsia;TransparencyKey=Color.Fuchsia;
            Enabled=false;
        }
        // Keep the overlay tiny: a screen-sized transparency window repaints
        // the whole desktop on every drag message and makes snapping laggy.
        public void SetNodes(List<Point> points){
            Rectangle bounds=Rectangle.Empty;
            foreach(Point point in points){
                Rectangle dot=new Rectangle(point.X-8,point.Y-8,16,16);
                bounds=bounds.IsEmpty?dot:Rectangle.Union(bounds,dot);
            }
            Nodes.Clear();Nodes.AddRange(points);
            if(!bounds.IsEmpty)SetBounds(bounds.X,bounds.Y,bounds.Width,bounds.Height);
            if(!Visible)Show();
            Invalidate();
        }
        protected override void OnPaint(PaintEventArgs e){
            base.OnPaint(e);
            using(Brush orange=new SolidBrush(Color.FromArgb(230,255,151,43))){
                foreach(Point point in Nodes){
                    int x=point.X-Left,y=point.Y-Top;
                    e.Graphics.FillEllipse(orange,x-4,y-4,8,8);
                }
            }
        }
    }
    private static SnapNodeOverlay snapNodes;
    private static void ShowSnapNodes(SnapCandidate candidate){
        var points=new List<Point>();
        if(candidate!=null&&candidate.Window!=null&&!candidate.Window.IsDisposed){
            Rectangle target=candidate.Window.Bounds;
            bool vertical=candidate.TargetEdge=="left"||candidate.TargetEdge=="right";
            double at=Math.Max(0.0,Math.Min(1.0,candidate.TargetRatio));
            int edgeX=vertical?(candidate.TargetEdge=="left"?target.Left:target.Right):0;
            int edgeY=vertical?0:(candidate.TargetEdge=="top"?target.Top:target.Bottom);
            // Draw the dot at the exact point the window will attach: the
            // candidate's own committed position on the target's edge. It is
            // never recomputed separately, so dot, preview and result agree.
            if(vertical){
                points.Add(new Point(edgeX,candidate.Position.Y));
            }else{
                points.Add(new Point(candidate.Position.X,edgeY));
            }
        }
        if(points.Count==0){HideSnapNodes();return;}
        if(snapNodes==null||snapNodes.IsDisposed)snapNodes=new SnapNodeOverlay();
        snapNodes.SetNodes(points);
    }
    private static void HideSnapNodes(){
        if(snapNodes!=null&&!snapNodes.IsDisposed&&snapNodes.Visible)snapNodes.Hide();
    }
    private static ForgeWindow draggingWindow;
    private static Rectangle draggingBounds;
    private static Dictionary<ForgeWindow,Rectangle> activeSnapGroupSnapshot;
    private SnapCandidate pendingSnap;
    private const int WM_ENTERSIZEMOVE = 0x0231;
    private const int WM_MOVING = 0x0216;
    private const int WM_SIZING = 0x0214;
    private const int WM_WINDOWPOSCHANGING = 0x0046;
    private const int WM_SYSCOMMAND = 0x0112;
    private const int SC_SIZE = 0xF000, SC_MAXIMIZE = 0xF030;
    private const int SC_RESTORE = 0xF120;
    private const int WMSZ_LEFT=1, WMSZ_RIGHT=2, WMSZ_TOP=3, WMSZ_TOPLEFT=4, WMSZ_TOPRIGHT=5;
    private const int WMSZ_BOTTOM=6, WMSZ_BOTTOMLEFT=7, WMSZ_BOTTOMRIGHT=8;
    private const uint SWP_NOSIZE=0x0001, SWP_NOMOVE=0x0002;
    private const uint SWP_NOZORDER=0x0004, SWP_NOREDRAW=0x0008, SWP_NOACTIVATE=0x0010;
    [StructLayout(LayoutKind.Sequential)]
    private struct NativeRect {
        public int Left,Top,Right,Bottom;
        public Rectangle Bounds {get {return Rectangle.FromLTRB(Left,Top,Right,Bottom);}}
        public void MoveTo(Point location){
            int width=Right-Left,height=Bottom-Top;
            Left=location.X;Top=location.Y;Right=Left+width;Bottom=Top+height;
        }
    }
    [StructLayout(LayoutKind.Sequential)]
    private struct NativeWindowPos {
        public IntPtr Window,InsertAfter;
        public int X,Y,Width,Height;
        public uint Flags;
    }
    private sealed class SnapCandidate {
        public ForgeWindow Window;
        public string OwnEdge,TargetEdge;
        public double OwnRatio,TargetRatio;
        public int MinimumWidth;
        public int BottomWidth;
        public Point Position;
        public Size Size;
        public int Score;
        public bool GlobalLeftmost;
    }
    private string attachedTo { get; set; }
    private string ownEdge { get; set; }
    private string targetEdge { get; set; }
    private int nodeSteps { get; set; }
    // Bottom attachments preserve the exact selected parent-node offset when
    // the toolbar or its row is resized; a width-relative ratio makes it drift.
    private int bottomNodeOffset { get; set; }
    // Preserve the exact selected toolbar node in pixels. Unlike a ratio, this
    // remains the same node when the toolbar or an attached window is resized.
    private int toolbarNodeOffset { get; set; }
    // Persist ratios instead of a fixed 50px offset: windows remain attached
    // to corresponding nodes when either window is resized or its DPI changes.
    private double ownNodeRatio { get; set; }
    private double targetNodeRatio { get; set; }
    private static bool movingAttached, loadingLayout, movingSnapGroupAsUnit;
    private static string hoveredKey = "";
    private static readonly Dictionary<string,string[]> lastLayout = new Dictionary<string,string[]>();
    private static bool workspaceExplicitlyOpened;
    private Panel contentHost;
    private Panel bottomLeftCorner,bottomRightCorner;
    private Panel resizeCover;
    private Panel forgeTitleBar;
    private Label forgeTitleLabel;
    private Button forgeCloseButton, forgeMaximizeButton, forgeMinimizeButton, forgeFloatButton;
    private FormWindowState previousWindowState=FormWindowState.Normal;
    private bool snapGroupRestoreQueued;
    private static Timer hoverTimer;
    [DllImport("user32.dll")]
    private static extern IntPtr WindowFromPoint(Point point);
    [DllImport("user32.dll")]
    private static extern bool IsChild(IntPtr parent,IntPtr child);
    private static string LayoutPath {
        get {return Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),"FreedomForge","desktop-window-layout-v2.tsv");}
    }
    // v1 rows kept node offsets in 50px steps. Read them once so a saved snap
    // group restores at the same pixel position on the new node grid.
    private static string LegacyLayoutPath {
        get {return Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),"FreedomForge","desktop-window-layout-v1.tsv");}
    }
    private string LayoutId {get {return workshopKey==null?"main":workshopKey;}}
    private const int WM_EXITSIZEMOVE = 0x0232;
    private const int WM_NCHITTEST = 0x0084;
    private const int WM_NCCALCSIZE = 0x0083;
    private const int WM_NCACTIVATE = 0x0086;
    private const int WM_NCPAINT = 0x0085;
    private const int HTCLIENT = 1;
    private const int HTLEFT = 10, HTRIGHT = 11, HTTOP = 12, HTTOPLEFT = 13, HTTOPRIGHT = 14, HTBOTTOM = 15, HTBOTTOMLEFT = 16, HTBOTTOMRIGHT = 17;
    private const int WS_THICKFRAME = 0x00040000, WS_MINIMIZEBOX = 0x00020000, WS_MAXIMIZEBOX = 0x00010000, WS_SYSMENU = 0x00080000;
    private const int WS_CAPTION=0x00C00000;
    [DllImport("user32.dll",SetLastError=true)]
    private static extern IntPtr BeginDeferWindowPos(int numWindows);
    [DllImport("user32.dll",SetLastError=true)]
    private static extern IntPtr DeferWindowPos(IntPtr batch,IntPtr hwnd,IntPtr insertAfter,
        int x,int y,int cx,int cy,uint flags);
    [DllImport("user32.dll",SetLastError=true)]
    private static extern bool EndDeferWindowPos(IntPtr batch);
    [DllImport("user32.dll")]
    private static extern bool ReleaseCapture();
    private const int WM_NCLBUTTONDOWN = 0x00A1;
    protected override CreateParams CreateParams {
        get { CreateParams cp=base.CreateParams; if(TopLevel){cp.Style&=~WS_CAPTION;cp.Style|=WS_THICKFRAME|WS_MINIMIZEBOX|WS_MAXIMIZEBOX|WS_SYSMENU;} return cp; }
    }
    public static int ExitCode = 0;
    private static void Trace(string message)
    {
        try {
            string path=Path.Combine(Path.GetTempPath(),"Freedom_Forge_Desktop_Trace.txt");
            File.AppendAllText(path,DateTime.UtcNow.ToString("o")+" [window] "+message+Environment.NewLine);
        } catch { }
    }
    private static void TraceError(string stage, Exception error)
    {
        Trace(stage+": "+error.ToString());
        try {
            string path=Path.Combine(Path.GetTempPath(),"Freedom_Forge_Desktop_Error.txt");
            File.WriteAllText(path,stage+Environment.NewLine+error.ToString());
        } catch { }
    }
    public ForgeWindow(string url, string storagePath, string runtimePath, string appRoot)
        : this(url,storagePath,runtimePath,appRoot,null) { }
    public ForgeWindow(string url, string storagePath, string runtimePath, string appRoot,string windowKey)
    {
        appUrl=url; storage=storagePath; runtime=runtimePath; forgeRoot=appRoot;
        // Window identity must exist before restoring geometry or building
        // native chrome; child windows are never the main workspace.
        workshopKey=windowKey;
        Trace("Native window constructor entered.");
        SetCurrentProcessExplicitAppUserModelID(ForgeAppUserModelId);
        ShowIcon=true; ShowInTaskbar=true; FormBorderStyle=FormBorderStyle.None; MinimizeBox=true; MaximizeBox=true;
        Text="Freedom Forge"; Width=1440; Height=960; MinimumSize=new Size(960,640);
        try { var iconPath=Path.Combine(appRoot,"resources","forge.ico"); if(File.Exists(iconPath))Icon=new Icon(iconPath); } catch(Exception ex) { Trace("Optional window icon unavailable: "+ex.Message); }
        StartPosition=FormStartPosition.CenterScreen; BackColor=Color.FromArgb(18,19,28);
        Padding=new System.Windows.Forms.Padding(FloatingWindowInset);
        DoubleBuffered=true;ResizeRedraw=true;
        // WebView2 lives in a separate fill-layout content host, below the single
        // native Forge header. Never rely on web-page padding to clear chrome.
        contentHost=new Panel();contentHost.Dock=DockStyle.Fill;
        contentHost.BackColor=BackColor;contentHost.Padding=System.Windows.Forms.Padding.Empty;
        Controls.Add(contentHost);
        view=new WebView2(); view.Dock=DockStyle.Fill; view.DefaultBackgroundColor=BackColor;
        contentHost.Controls.Add(view); Shown+=Initialize; FormClosing+=CheckClose;
        InitializeBottomCornerFills();
        contentHost.SizeChanged+=delegate { UpdateBottomCornerFills();UpdateResizeCover(); };
        SizeChanged+=delegate { UpdateOuterCornerCut(); };
        PaddingChanged+=delegate { UpdateOuterCornerCut(); };
        contentHost.LocationChanged+=delegate { UpdateBottomCornerFills(); };
        Resize+=delegate {
            UpdateResizeCover();
            // The DWM redirection surface is resized (and its freshly painted
            // content discarded) when the resize commits, so a paint issued
            // synchronously inside WM_SIZE is thrown away before it is ever
            // composited — that is the white sliver on every fresh edge
            // strip. Queue the repaint instead: it runs on the next pump,
            // after the surface resize has committed, and sticks.
            if(IsHandleCreated&&!IsDisposed)BeginInvoke(new Action(delegate {
                if(!IsHandleCreated||IsDisposed||resizeCover==null||resizeCover.IsDisposed)return;
                Invalidate(true);Update();
                resizeCover.Invalidate();resizeCover.Update();
            }));
        };
        // Windows repaints the outer border in the system accent color when focus
        // or size changes. Reapply the orange frame color on those events.
        Activated+=delegate { if(TopLevel)StyleNativeWindowBorder(); };
        Deactivate+=delegate { if(TopLevel)StyleNativeWindowBorder(); };
        ResizeEnd+=delegate { if(TopLevel)StyleNativeWindowBorder(); };
        // While a snap group is being dragged as one unit, its captured bounds
        // are authoritative. Never recompute members from each other mid-drag.
        LocationChanged+=delegate {
            if(WindowState==FormWindowState.Normal&&Visible)lastNormalBounds=Bounds;
            if(movingSnapGroupAsUnit||movingAttached)return;
            FollowConnectedWindows(this);InvalidateAllNodeFrames();
        };
        SizeChanged+=delegate {
            if(WindowState==FormWindowState.Normal&&Visible)lastNormalBounds=Bounds;
            if(movingSnapGroupAsUnit||movingAttached)return;
            FollowConnectedWindows(this);InvalidateAllNodeFrames();
        };
        Shown+=delegate{if(WindowState==FormWindowState.Normal)lastNormalBounds=Bounds;};
        Resize+=delegate{
            FormWindowState currentState=WindowState;
            if(currentState==FormWindowState.Normal&&Visible&&previousWindowState==FormWindowState.Normal)lastNormalBounds=Bounds;
            // Minimized from outside Forge (Show desktop, Win+M): there is no
            // fresh picture, so an old one must not be used on the way back.
            if(currentState!=previousWindowState)ResetChromeHover();
            if(currentState==FormWindowState.Minimized&&!ShowInTaskbar&&IsHandleCreated&&Left>-30000)
                SetWindowPos(Handle,IntPtr.Zero,-32000,-32000,0,0,SWP_NOSIZE|SWP_NOZORDER|SWP_NOACTIVATE);
            if(currentState==FormWindowState.Minimized&&previousWindowState!=FormWindowState.Minimized){
                minimizedFromMaximized=previousWindowState==FormWindowState.Maximized;
                if(!minimizeAnimated){
                    if(minimizedPicture!=null){minimizedPicture.Dispose();minimizedPicture=null;}
                    minimizedBounds=previousWindowState==FormWindowState.Normal?lastNormalBounds:Rectangle.Empty;
                }
                minimizeAnimated=false;
            }
            bool restoredFromTaskbar=previousWindowState==FormWindowState.Minimized&&
                currentState==FormWindowState.Normal;
            previousWindowState=currentState;
            if(restoredFromTaskbar)QueueTaskbarSnapGroupRestore();
        };
        VisibleChanged+=delegate {InvalidateAllNodeFrames();};
        // The animated WebView loading overlay owns the only visible bootstrap
        // indicator; avoid a native text-only splash before it appears.
        // The primary window is a hidden host; workshops are independent top-level Forms.
        if(mainWindow==null){
            mainWindow=this;RestoreWindowLocation(this);StartHoverTracking();
            // The first visible Forge surface should be the Tools sidebar.
            // Keep this WebView2 host alive invisibly for shared server/window state.
            Opacity=0;ShowInTaskbar=false;
        }
        InitializeForgeTitleBar();
        InitializeForgeResizeGrips();
    }
    private async void Initialize(object sender, EventArgs args)
    {
        try {
            Trace("WebView2 initialization started.");
            string sessionStorage=Path.Combine(storage,"sessions",Guid.NewGuid().ToString("N"));
            Directory.CreateDirectory(sessionStorage);
            Trace("Creating WebView2 environment.");
            CoreWebView2Environment environment=sharedEnvironment;
            if(environment==null){
                var options=new CoreWebView2EnvironmentOptions();
                // GPU compositing lets WebView2 keep up with live window
                // resizing; software rendering re-rasterised the whole page on
                // every resize step. If a GPU/driver shows blank or black
                // windows, create user_data\disable-gpu to fall back.
                if(File.Exists(Path.Combine(forgeRoot,"user_data","disable-gpu"))){
                    options.AdditionalBrowserArguments="--disable-gpu";
                    Trace("WebView2 GPU disabled by user_data\\disable-gpu.");
                }
                environment=await CoreWebView2Environment.CreateAsync(runtime,sessionStorage,options);
                if(sharedEnvironment==null)sharedEnvironment=environment;
            }
            Trace("WebView2 environment ready (shared with primary window).");
            Trace("Initializing WebView2 control.");
            await view.EnsureCoreWebView2Async(environment);
            Trace("WebView2 control initialized.");
            var settings=view.CoreWebView2.Settings;
            settings.IsStatusBarEnabled=false; settings.AreDevToolsEnabled=false;
            settings.AreDefaultContextMenusEnabled=false; settings.IsZoomControlEnabled=false;
            view.CoreWebView2.WebMessageReceived+=HandleMessage;
            view.CoreWebView2.NewWindowRequested+=delegate(object s,CoreWebView2NewWindowRequestedEventArgs e){
                e.Handled=true; OpenExternalInDefaultBrowser(e.Uri);
            };
            view.CoreWebView2.NavigationStarting+=delegate(object s,CoreWebView2NavigationStartingEventArgs e){
                if(!e.Uri.StartsWith(appUrl,StringComparison.Ordinal)&&e.Uri!="about:blank"&&!e.Uri.StartsWith("blob:"+new Uri(appUrl).GetLeftPart(UriPartial.Authority),StringComparison.Ordinal)){
                    e.Cancel=true; if(e.IsUserInitiated)OpenExternalInDefaultBrowser(e.Uri);
                }
            };
            view.CoreWebView2.DownloadStarting+=SaveDownload;
            view.CoreWebView2.NavigationCompleted+=delegate(object s,CoreWebView2NavigationCompletedEventArgs e) {
                Trace(e.IsSuccess ? "Forge editor navigation succeeded." : "Forge editor navigation failed: "+e.WebErrorStatus.ToString());
                if(!e.IsSuccess)return;
                // Navigation success is not enough: dynamic workshop HTML may still
                // be fetching records/models. The page posts window-ready itself.
                // Navigation and WebView2 must finish before creating the first
                // independent tools window. The main desktop is only a workspace;
                // the global navigation rail is a separate, minimizable Form.
                if(workshopKey==null && !openedDefaultSidebar){
                    openedDefaultSidebar=true;
                    BeginInvoke(new Action(delegate {
                        if(IsDisposed)return;
                        try { OpenWorkshop("sidebar-main"); }
                        catch(Exception error){ TraceError("Opening default sidebar failed",error); }
                    }));
                }
            };
            view.CoreWebView2.ProcessFailed+=delegate(object s,CoreWebView2ProcessFailedEventArgs e) {
                Trace("WebView2 process failed: "+e.ProcessFailedKind.ToString());
            };
            initialized=true; Trace("Loading local editor page.");
            view.CoreWebView2.Navigate(workshopKey==null ? appUrl : appUrl+"?workshop="+Uri.EscapeDataString(workshopKey));
        } catch(Exception error) {
            string stage=workshopKey==null?"Main desktop window":"Workshop "+workshopKey;
            TraceError(stage+" initialization failed",error);
            // One failed child must never shut down the healthy primary window.
            if(workshopKey==null)ExitCode=1;
            string summary=error.GetType().Name+" (0x"+error.HResult.ToString("X8")+"): "+error.Message;
            MessageBox.Show(this,stage+" could not open.\n\n"+summary+
                "\n\nDiagnostics: %TEMP%\\Freedom_Forge_Desktop_Error.txt"+
                "\nThe main Forge window and your edits are unaffected.",
                "Freedom Forge - Window Error",MessageBoxButtons.OK,MessageBoxIcon.Error);
            allowClose=true; Close();
        }
    }
    private void HandleMessage(object sender, CoreWebView2WebMessageReceivedEventArgs args)
    {
        if(!args.Source.StartsWith(appUrl,StringComparison.Ordinal))return;
        string message;
        try { message=args.TryGetWebMessageAsString(); } catch { return; }
        if(message=="forge-resize-painted"){resizePaintedAt=DateTime.UtcNow;return;}
        if(message=="forge-first-paint"){RevealFirstPaint();return;}
        if(message=="forge-restore-painted"){
            PaintWait wait=pagePaintWait;
            if(wait!=null&&System.Threading.Interlocked.Decrement(ref wait.Pending)<=0)wait.Done.Set();
            return;
        }
        if(message.StartsWith("forge-rimbar:",StringComparison.Ordinal)){SetRimBar(message.Substring(13));return;}
        if(message.StartsWith("forge-min-width:",StringComparison.Ordinal)){
            int px;if(int.TryParse(message.Substring(16),out px))SetContentMinWidth(px);return;
        }
        if(message=="window-ready"){
            if(workshopKey=="sidebar-main" && mainWindow!=null && mainWindow!=this &&
               !workspaceExplicitlyOpened){
                mainWindow.Hide();
                Show();Activate();
            }
            if(view!=null)view.BringToFront();
            UpdateBottomCornerFills();
            if(forgeTitleBar!=null)forgeTitleBar.BringToFront();
            if(workshopKey!=null){Show();BringToFront();Activate();}
            UpdateWorkshopBar();
            BringForgeResizeGripsToFront();
            UpdateResizeCover();
            return;
        }
        if(message.StartsWith("window-load-error:",StringComparison.Ordinal)){
            // Report the failing component without hiding the rest of the ready
            // workshop. The browser renders an inline error in that component.
            Trace("Workshop component error: "+message.Substring("window-load-error:".Length));
            return;
        }
        // Background tools never re-cover the WebView. The window-wide shield
        // is bootstrap-only; JS owns individual loading regions after readiness.
        if(message=="window-loading")return;
        if(message.StartsWith("toolbar-hover:",StringComparison.Ordinal)){
            // Hovering the Tools sidebar no longer raises or activates windows.
            // Windows services own ordinary focus and stacking behaviour.
            return;
        }
        if(message=="toolbar-leave")return;
        if(message=="close-workshop" && workshopKey!=null){Close();return;}
        if(message.StartsWith("close-sidebar:",StringComparison.Ordinal)){
            var sidebarKey=message.Substring(14);
            if(Regex.IsMatch(sidebarKey,@"^sidebar-(main|section-[a-z0-9-]+)$")){
                ForgeWindow sidebar;
                if(workshops.TryGetValue(sidebarKey,out sidebar)&&!sidebar.IsDisposed)sidebar.Close();
            }
            return;
        }
        if(message=="focus-workshop"){
            if(WindowState==FormWindowState.Minimized)WindowState=FormWindowState.Normal;
            Show();Activate();BringToFront();
            if(IsToolbarWindow(LayoutId)||IsSnappedWindow(this))BringSnapGroupToFront(this);
            return;
        }
        if(!message.StartsWith("workshop:",StringComparison.Ordinal))return;
        string request=message.Substring(9);
        int separator=request.IndexOf('|');
        string requestedKey=separator>=0?request.Substring(0,separator):request;
        string requestedTitle=separator>=0?request.Substring(separator+1):null;
        Trace("Workshop request from "+LayoutId+": "+requestedKey+" (snapped="+IsSnappedWindow(this).ToString()+").");
        OpenWorkshop(requestedKey,requestedTitle);
    }
    private static Size SuggestedWorkshopSize(string key)
    {
        if(key.StartsWith("sidebar-"))return new Size(345,720);
        if(key=="tool-hash"||key=="tool-sources")return new Size(650,460);
        if(key=="tool-add"||key.StartsWith("tool-add-"))return new Size(800,590);
        if(key=="tool-mcdconv")return new Size(1120,840);
        if(key=="tool-trace"||key=="tool-review")return new Size(840,600);
        if(key=="tool-clips"||key=="tool-preview")return new Size(1130,740);
        if(key=="tool-props"||key=="tool-models"||key=="tool-materials")return new Size(1190,790);
        if(key=="tool-files"||key=="tool-databases")return new Size(1020,690);
        if(key=="tool-mods"||key=="tool-imports")return new Size(900,630);
        return new Size(940,640);
    }
    private static void PlaceWorkshopInClearSpace(ForgeWindow child)
    {
        if(child==null)return;
        Screen preferred=Screen.FromRectangle(child.Bounds);
        // By name: Screen objects are new on every call, so a reference
        // compare never matched and the primary screen always came first.
        Screen[] screens=Screen.AllScreens.OrderBy(screen=>screen.DeviceName==preferred.DeviceName?0:1).ToArray();
        ForgeWindow[] blockers=AllFloatingWindows().Where(window=>window!=child&&
            window.Visible&&!window.IsDisposed&&(window!=mainWindow||mainWindow.Opacity>0)).ToArray();
        Trace("Workshop placement: "+child.LayoutId+" at "+child.Bounds.ToString()+" screen "+preferred.WorkingArea.ToString()+" blockers "+String.Join(" ",blockers.Select(b=>b.LayoutId+"="+b.Bounds.ToString()).ToArray()));
        // Its own screen first, with a gap round other windows and then
        // touching them, before any other screen: a wide workshop left beside
        // the toolbar had no gapped spot on its screen and jumped screens.
        foreach(Screen screen in screens)
        foreach(int clearance in new int[]{WorkshopOpeningClearance,0}){
            if(clearance==0&&screen.DeviceName!=preferred.DeviceName)continue;
            Rectangle area=screen.WorkingArea;
            int width=Math.Min(child.Width,area.Width),height=Math.Min(child.Height,area.Height);
            if(width<child.MinimumSize.Width||height<child.MinimumSize.Height)continue;
            int maxX=area.Right-width,maxY=area.Bottom-height;
            int startX=Math.Max(area.Left,Math.Min(child.Left,maxX));
            int startY=Math.Max(area.Top,Math.Min(child.Top,maxY));
            for(int radius=0;radius<Math.Max(area.Width,area.Height);radius+=40){
                for(int y=Math.Max(area.Top,startY-radius);y<=Math.Min(maxY,startY+radius);y+=40){
                    for(int x=Math.Max(area.Left,startX-radius);x<=Math.Min(maxX,startX+radius);x+=40){
                        Rectangle proposed=new Rectangle(x,y,width,height);
                        if(blockers.Any(window=>proposed.IntersectsWith(
                            Rectangle.Inflate(window.Bounds,clearance,clearance))))continue;
                        if(child.Width!=width||child.Height!=height)child.Size=new Size(width,height);
                        child.Location=proposed.Location;return;
                    }
                }
            }
        }
        // A busy snap group can occupy every clear slot. Still keep the new
        // editor fully inside a connected display; OpenWorkshop activates it
        // after showing, so it remains visible above the overlapping group.
        Rectangle fallback=preferred.WorkingArea;
        int fallbackWidth=Math.Min(child.Width,fallback.Width);
        int fallbackHeight=Math.Min(child.Height,fallback.Height);
        if(fallbackWidth>=child.MinimumSize.Width&&fallbackHeight>=child.MinimumSize.Height&&
           (child.Width!=fallbackWidth||child.Height!=fallbackHeight))
            child.Size=new Size(fallbackWidth,fallbackHeight);
        child.Location=new Point(
            Math.Max(fallback.Left,Math.Min(child.Left,fallback.Right-child.Width)),
            Math.Max(fallback.Top,Math.Min(child.Top,fallback.Bottom-child.Height)));
    }
    private void OpenWorkshop(string key)
    {
        OpenWorkshop(key,null);
    }
    private void OpenWorkshop(string key,string displayTitle)
    {
        // Legacy Trace links now open the integrated File Viewer tab.
        if(key=="trace"||key=="tool-trace")key="tool-files";
        if(key=="main"){
            if(mainWindow!=null&&!mainWindow.IsDisposed){
                workspaceExplicitlyOpened=true;
                mainWindow.Opacity=1;mainWindow.ShowInTaskbar=true;
                mainWindow.Show();mainWindow.Activate();
            }
            return;
        }
        if(!Regex.IsMatch(key,@"^(mods|trace|live|preview|clips|files|data|imports|content|sources|review|(section|tool)-[a-z0-9_-]+|sidebar-(main|section-[a-z0-9-]+))$"))return;
        ForgeWindow existing;
        if(workshops.TryGetValue(key,out existing) && !existing.IsDisposed){
            if(existing.WindowState==FormWindowState.Minimized)existing.WindowState=FormWindowState.Normal;
            existing.Show();existing.Activate();existing.BringToFront();
            if(IsToolbarWindow(existing.LayoutId)||IsSnappedWindow(existing))BringSnapGroupToFront(existing);
            HighlightWorkshop(existing.LayoutId);return;
        }
        ForgeWindow child=null;
        try{
        child=new ForgeWindow(appUrl,storage,runtime,forgeRoot,key);
        // The toolbar's own label wins so a tool window is named exactly as
        // the entry that opened it. Fall back to the derived key label.
        string title=key.Replace("tool-", "").Replace("section-", "").Replace('-', ' ');
        if(!String.IsNullOrWhiteSpace(displayTitle))title=displayTitle.Trim();
        else if(key=="tool-props")title="3D Props Viewer & Placer";
        else if(key=="tool-preview")title="Animation Preview";
        else if(key=="tool-clips")title="Create a Move";
        else if(key=="tool-moves")title="Move Library";
        else if(key=="tool-add")title="Add New Content";
        else if(key=="tool-mcdconv")title="Blender to MCD converter";
        child.Text="Freedom Forge — "+title;
        ForgeWindow placementOwner=this;
        if(placementOwner.IsDisposed||!placementOwner.Visible||!placementOwner.TopLevel)
            placementOwner=mainWindow!=null&&!mainWindow.IsDisposed?mainWindow:this;
        Rectangle usable=Screen.FromControl(placementOwner).WorkingArea;
        Size desired=SuggestedWorkshopSize(key);
        child.MinimumSize=key.StartsWith("sidebar-")?new Size(250,310):new Size(480,340);
        child.Size=new Size(Math.Max(child.MinimumSize.Width,Math.Min(desired.Width,usable.Width-24)),
            Math.Max(child.MinimumSize.Height,Math.Min(desired.Height,usable.Height-24)));
        child.ShowInTaskbar=true;child.StartPosition=FormStartPosition.CenterScreen;
        // Editors and navigation sidebars always open as independent native
        // windows. Magnetic attachment is a separate, explicit drag gesture.
        if(key.StartsWith("sidebar-")){
            child.StartPosition=FormStartPosition.Manual;
            var area=Screen.FromControl(placementOwner).WorkingArea;
            int preferredX=placementOwner.Left-child.Width+30;
            int x=Math.Max(area.Left,Math.Min(preferredX,area.Right-child.Width));
            int y=Math.Max(area.Top,Math.Min(placementOwner.Top,area.Bottom-child.Height));
            child.Location=new Point(x,y);
            child.Text=key=="sidebar-main"?("Freedom Forge "+ForgeVersion()).Trim():"Freedom Forge — "+key.Substring(16).Replace('-', ' ')+" tools";
        } else {
            // Launch from the visible window that received the request, not
            // the hidden main host. Keep new tools on the same monitor as the
            // Tools sidebar and position them beside that sidebar.
            child.StartPosition=FormStartPosition.Manual;
            var area=Screen.FromControl(placementOwner).WorkingArea;
            int cascade=(workshops.Count%7)*24;
            int x=Math.Max(area.Left,Math.Min(placementOwner.Right+24+cascade,area.Right-child.Width));
            int y=Math.Max(area.Top,Math.Min(placementOwner.Top+48+cascade,area.Bottom-child.Height));
            child.Location=new Point(x,y);
        }
        Rectangle beforeRestore=child.Bounds;
        RestoreWindowLocation(child);
        bool savedSpot=child.Bounds!=beforeRestore;
        // Toolbar windows are always anchors. Other windows keep a saved snap
        // link only when its parent toolbar/group is currently available.
        if(IsToolbarWindow(child.LayoutId)||
           (!String.IsNullOrEmpty(child.attachedTo)&&
            !IsToolbarGroupMember(FindLayoutWindow(child.attachedTo)))){
            child.attachedTo=null;child.ownEdge=null;child.targetEdge=null;
            child.ownNodeRatio=0;child.targetNodeRatio=0;
        }
        workshops[key]=child;
        ForgeWindow restoredParent=String.IsNullOrEmpty(child.attachedTo)?null:FindLayoutWindow(child.attachedTo);
        bool restoredPositionOccupied=restoredParent!=null&&AllFloatingWindows().Any(window=>
            window!=child&&window!=restoredParent&&window.Visible&&
            (window!=mainWindow||mainWindow.Opacity>0)&&child.Bounds.IntersectsWith(window.Bounds));
        if(restoredPositionOccupied){
            Trace("Discarding occupied saved snap position for "+key+".");
            child.attachedTo=null;child.ownEdge=null;child.targetEdge=null;
            child.ownNodeRatio=0;child.targetNodeRatio=0;child.nodeSteps=0;
            restoredParent=null;
        }
        if(restoredParent!=null)FollowConnectedWindows(restoredParent);
        else if(!IsToolbarWindow(child.LayoutId)){
            // A window the user left somewhere reopens there while nothing
            // actually covers that spot. The clear-space search keeps a gap
            // round other windows, so a wide workshop left beside the
            // toolbar fit nowhere on its screen and jumped to the other one.
            bool savedSpotFree=savedSpot&&!AllFloatingWindows().Any(window=>
                window!=child&&window.Visible&&!window.IsDisposed&&
                (window!=mainWindow||mainWindow.Opacity>0)&&child.Bounds.IntersectsWith(window.Bounds));
            if(!savedSpotFree)PlaceWorkshopInClearSpace(child);
        }
        NormalizeSideBySideGroup(child);
        UpdateWorkshopBar();
        child.FormClosed+=delegate {
            ForgeWindow current;
            if(workshops.TryGetValue(key,out current) && Object.ReferenceEquals(current,child))workshops.Remove(key);
            if(key.StartsWith("sidebar-"))RestoreRailOwner(key);
            // An editor closed individually leaves the other windows open.
            // Closing the global Tools toolbar instead requests a complete
            // application shutdown in CheckClose, without a fallback launcher.
            if(mainWindow!=null && !mainWindow.IsDisposed &&
               !workspaceExplicitlyOpened &&
               !workshops.Values.Any(w=>w!=null && !w.IsDisposed)){
                ForgeWindow host=mainWindow;
                host.BeginInvoke(new Action(delegate {
                    if(host.IsDisposed || workspaceExplicitlyOpened ||
                       workshops.Values.Any(w=>w!=null && !w.IsDisposed))return;
                    host.Close();
                }));
            }
            UpdateWorkshopBar();
        };
        // Hidden from the screen until its page has drawn (forge-first-paint):
        // shown at once it flashed blank and black before the loading cover.
        child.firstPaintPending=true;
        if(child.IsHandleCreated)SetCloak(child,true);
        // Snapping rebuilds the handle while the page is still loading: the
        // new handle stays hidden too until the first paint, or it showed
        // blank for a frame. After the reveal a rebuilt handle is left alone.
        child.HandleCreated+=delegate{if(child.firstPaintPending)SetCloak(child,true);};
        {
            var openTimer=new Timer();openTimer.Interval=2500;
            openTimer.Tick+=delegate{openTimer.Stop();openTimer.Dispose();child.RevealFirstPaint();};
            openTimer.Start();
        }
        child.Show();
        FollowConnectedWindows(child);
        UpdateWorkshopBar();
        // Layout and snap-group updates can adjust z-order/taskbar state.
        // Activate only after those updates so the requested workshop stays
        // visible above the toolbar and its already-open snapped windows.
        child.BringToFront();
        child.Activate();
        Trace("Workshop shown: "+key+" at "+child.Left.ToString(CultureInfo.InvariantCulture)+","+
            child.Top.ToString(CultureInfo.InvariantCulture)+" "+child.Width.ToString(CultureInfo.InvariantCulture)+"x"+
            child.Height.ToString(CultureInfo.InvariantCulture)+".");
        }
        catch(Exception error) {
            TraceError("Opening workshop "+key+" failed",error);
            ForgeWindow active;
            if(workshops.TryGetValue(key,out active) && Object.ReferenceEquals(active,child))workshops.Remove(key);
            if(child!=null)try { child.Dispose(); } catch { }
            UpdateWorkshopBar();
            MessageBox.Show(this,"Workshop "+key+" could not open: "+error.Message+
                "\n\nSee %TEMP%\\Freedom_Forge_Desktop_Error.txt", "Freedom Forge - Workshop Error",
                MessageBoxButtons.OK,MessageBoxIcon.Error);
        }
    }
    private static void RestoreRailOwner(string sidebarKey)
    {
        var ownerKey=sidebarKey=="sidebar-main"?null:sidebarKey.Substring(8);
        ForgeWindow owner=null;
        if(ownerKey==null)owner=mainWindow;
        else workshops.TryGetValue(ownerKey,out owner);
        if(owner==null||owner.IsDisposed||!owner.initialized)return;
        try{owner.view.CoreWebView2.ExecuteScriptAsync("window.forgeSidebarRestored && window.forgeSidebarRestored()");}
        catch(Exception error){Trace("Sidebar restore message unavailable: "+error.Message);}
    }
    // The Tools sidebar is the first visible Forge window; the underlying
    // workspace is intentionally hidden.  A drag release must depend on the
    // MOVING workshop's state, not the visibility of the hidden workspace.
    // Otherwise the orange ghost renders correctly but no snap is committed.
    private static bool CanCommitSnapOnRelease(bool topLevel, bool disposed,
        FormWindowState windowState)
    {
        return topLevel && !disposed && windowState==FormWindowState.Normal;
    }
    private void TryDockAfterDrag(SnapCandidate preview)
    {
        if(!CanCommitSnapOnRelease(TopLevel,IsDisposed,WindowState))return;
        // Commit precisely the candidate drawn as the translucent preview.
        // Do not re-search or require the invisible main WebView host.
        if(preview!=null && preview.Window!=null)
            Trace("Committing snap preview: "+LayoutId+" to "+preview.Window.LayoutId+
                " at "+preview.Position.X.ToString(CultureInfo.InvariantCulture)+","+
                preview.Position.Y.ToString(CultureInfo.InvariantCulture));
        SnapToPerimeterNode(preview);
        PersistWindowLayout();
    }
    protected override void WndProc(ref Message message)
    {
        if(message.Msg==WM_GETMINMAXINFO&&TopLevel&&message.LParam!=IntPtr.Zero){
            // Maximize to the work area of the monitor the window is on.
            // Windows reads MaxPosition relative to that monitor, so a
            // screen-coordinate MaximizedBounds pushed second-monitor windows
            // off every display and the maximize was dropped.
            base.WndProc(ref message);
            NativeMinMaxInfo info=(NativeMinMaxInfo)Marshal.PtrToStructure(message.LParam,typeof(NativeMinMaxInfo));
            Screen screen=Screen.FromHandle(Handle);
            Rectangle work=screen.WorkingArea,monitor=screen.Bounds;
            info.MaxPosition=new Point(work.Left-monitor.Left,work.Top-monitor.Top);
            info.MaxSize=new Point(work.Width,work.Height);
            info.MaxTrackSize=new Point(Math.Max(info.MaxTrackSize.X,work.Width),Math.Max(info.MaxTrackSize.Y,work.Height));
            Marshal.StructureToPtr(info,message.LParam,false);
            message.Result=IntPtr.Zero;return;
        }
        if(message.Msg==WM_SYSCOMMAND&&TopLevel){
            long swipeCommand=message.WParam.ToInt64()&0xfff0L;
            if(swipeCommand==SC_MINIMIZE_CMD&&WindowState!=FormWindowState.Minimized){
                // Taskbar or system-menu minimize: the same swipe as the button.
                if(IsToolbarWindow(LayoutId)){MinimizeSnapGroup(this);message.Result=IntPtr.Zero;return;}
                if(IsSnappedWindow(this)){
                    // A snapped window goes down with its group, through the
                    // toolbar that keeps the group's taskbar entry.
                    ForgeWindow bar=SnapGroup(this).FirstOrDefault(w=>IsToolbarWindow(w.LayoutId));
                    if(bar!=null)MinimizeSnapGroup(bar);
                    message.Result=IntPtr.Zero;return;
                }
                AnimateMinimize(new ForgeWindow[]{this});
            }
            // Restore on a window that is already normal did nothing useful
            // and grew it by the frame width each time.
            if(swipeCommand==SC_RESTORE&&WindowState==FormWindowState.Normal){message.Result=IntPtr.Zero;return;}
            if((swipeCommand==SC_MAXIMIZE&&WindowState==FormWindowState.Normal&&!IsSnappedWindow(this)&&!IsToolbarWindow(LayoutId))||
               (swipeCommand==SC_RESTORE&&WindowState==FormWindowState.Maximized)){
                ToggleForgeMaximize();message.Result=IntPtr.Zero;return;
            }
            if(swipeCommand==SC_RESTORE&&WindowState==FormWindowState.Minimized){
                IEnumerable<ForgeWindow> restoring=(IsToolbarWindow(LayoutId)||IsSnappedWindow(this))
                    ?(IEnumerable<ForgeWindow>)SnapGroup(this):new ForgeWindow[]{this};
                AnimateRestore(restoring);
            }
        }
        if(message.Msg==WM_SYSCOMMAND&&TopLevel){
            long command=message.WParam.ToInt64()&0xfff0L;
            // Forge owns resizing completely. The system menu's Size command
            // (Alt+Space → Size) would start Windows' native sizing modal
            // loop with its own preview chrome and snap behaviour, which
            // bypasses every Forge constraint. Veto SC_SIZE for every
            // top-level Forge window, snapped or floating; resizing happens
            // only through the Forge frame-band grips. A snapped window
            // also never maximizes from the system menu.
            if(command==SC_SIZE||(command==SC_MAXIMIZE&&IsSnappedWindow(this))){
                message.Result=IntPtr.Zero;return;
            }
        }
        if(message.Msg==WM_SYSCOMMAND&&TopLevel&&
           (IsToolbarWindow(LayoutId)||IsSnappedWindow(this))&&
           (message.WParam.ToInt64()&0xfff0L)==SC_RESTORE){
            // Queue once so Windows can finish changing this window's state
            // before the group restore verifies visibility and raises peers.
            QueueTaskbarSnapGroupRestore();
        }
        // Preserve a full client area under the Forge title bar. The native
        // resizing frame still works through our WM_NCHITTEST edge zones.
        // Without this Windows reserves a light non-client strip at the top.
        if(message.Msg==WM_NCCALCSIZE && TopLevel){
            message.Result=IntPtr.Zero;return;
        }
        // Windows can repaint its caption after deactivation, recreating the
        // white strip even on a captionless, resizable Form. Prevent native
        // non-client painting in BOTH focus states; the Forge title is client UI.
        if((message.Msg==WM_NCACTIVATE||message.Msg==WM_NCPAINT) &&
           TopLevel){message.Result=new IntPtr(1);return;}
        if(message.Msg==WM_WINDOWPOSCHANGING&&TopLevel&&message.LParam!=IntPtr.Zero){
            NativeWindowPos changing=(NativeWindowPos)Marshal.PtrToStructure(message.LParam,typeof(NativeWindowPos));
            // No per-message trace here: this fires several times per resize
            // step, and a synchronous file append on each one made the window
            // trail the cursor. Resize begin/finish are still traced.
            // A pure z-order change means Windows stacked one window of a snap
            // group on its own. The group shares one z layer, so re-band every
            // member: updating one updates all of them.
            bool pureZOrderChange=(changing.Flags&(SWP_NOMOVE|SWP_NOSIZE))==(SWP_NOMOVE|SWP_NOSIZE)&&
                (changing.Flags&SWP_NOZORDER)==0;
            ConstrainWindowPos(ref changing);
            // Minimized without a taskbar button (a snapped window): Windows
            // parks it as a small title strip at the bottom-left of the
            // screen. Park it off screen instead, like a taskbar window; the
            // restore goes back to its saved place either way.
            if(!ShowInTaskbar&&IsHandleCreated&&IsIconicWindow(Handle)&&(changing.Flags&SWP_NOMOVE)==0){
                changing.X=-32000;changing.Y=-32000;
            }
            Marshal.StructureToPtr(changing,message.LParam,false);
            // The cut corner follows the final size before Windows moves
            // the pixels: set afterwards it lagged a frame, clipping the new
            // area blank.
            if((changing.Flags&SWP_NOSIZE)==0){
                ApplyOuterCornerCut(changing.Width,changing.Height);
            }
            if(pureZOrderChange&&!raisingSnapGroup&&!loadingLayout)QueueSnapGroupZBand();
        }
        if(message.Msg==WM_SIZING && TopLevel && message.LParam!=IntPtr.Zero){
            // Defensive net only: with WM_NCHITTEST answering HTCLIENT on
            // every edge zone and SC_SIZE vetoed, no Forge gesture can start
            // Windows' sizing loop any more. If a loop somehow begins anyway
            // (a future entry point), this coordination still clamps it to
            // the same Forge constraints and keeps the snap group consistent.
            nativeResizeActive=true;
            foreach(ForgeWindow member in SnapGroup(this))member.ShowResizeCover();
            NativeRect proposed=(NativeRect)Marshal.PtrToStructure(message.LParam,typeof(NativeRect));
            Rectangle bounded=ConstrainResizeToArea(proposed.Bounds,Bounds,
                message.WParam.ToInt32(),SpanWorkArea(Bounds),MinimumSize);
            proposed.Left=bounded.Left;proposed.Top=bounded.Top;
            proposed.Right=bounded.Right;proposed.Bottom=bounded.Bottom;
            int sizingEdge=message.WParam.ToInt32();
            ConstrainSnappedSizing(ref proposed,sizingEdge);
            // Peer coordination may adjust the frame again; keep the final
            // Forge window inside the usable display after those changes too.
            bounded=ConstrainResizeToArea(proposed.Bounds,Bounds,sizingEdge,
                SpanWorkArea(Bounds),MinimumSize);
            proposed.Left=bounded.Left;proposed.Top=bounded.Top;
            proposed.Right=bounded.Right;proposed.Bottom=bounded.Bottom;
            Marshal.StructureToPtr(proposed,message.LParam,false);
            message.Result=new IntPtr(1);
            return;
        }
        if(message.Msg==WM_NCHITTEST && TopLevel && WindowState==FormWindowState.Normal){
            // The OS must never own a Forge resize. Even with WS_THICKFRAME
            // retained (for the DWM shadow/border colour), every frame-band
            // hit is answered with HTCLIENT so the native sizing loop cannot
            // start from a mouse press on an edge; the Forge grips handle it.
            long bits=message.LParam.ToInt64();
            int x=(short)(bits&0xffff),y=(short)((bits>>16)&0xffff);
            Point p=PointToClient(new Point(x,y));
            int w=ClientSize.Width,h=ClientSize.Height;
            bool left=p.X<8,right=p.X>=w-8,top=p.Y<8,bottom=p.Y>=h-8;
            int hit=0;
            // Diagonal resizing is disabled: corner zones fall through to the
            // nearest vertical edge, so even the native fallback never starts
            // a two-axis (diagonal) size gesture.
            if(left)hit=HTLEFT;else if(right)hit=HTRIGHT;
            else if(top)hit=HTTOP;else if(bottom)hit=HTBOTTOM;
            // The Forge resize grips own the window frame band, so mouse
            // resizing never reaches the Windows sizing loop. These native
            // zones remain only as a fallback while the grips are missing.
            // A snapped pane is fixed unless its top edge is attached to
            // another pane's bottom. Floating windows remain freely resizable.
            if(hit!=0){message.Result=new IntPtr(HTCLIENT);return;}
            // Resize edges take priority over the title label. Otherwise its
            // full-width caption hit area steals the toolbar's top resize edge.
            if(IsToolbarWindow(LayoutId)&&forgeTitleLabel!=null&&!forgeTitleLabel.IsDisposed){
                Rectangle title=forgeTitleLabel.RectangleToScreen(forgeTitleLabel.ClientRectangle);
                if(title.Contains(new Point(x,y))){
                    // Route toolbar drags through Forge's captured snap-group
                    // drag path. Windows' native caption move can lose the
                    // snapped group anchor when the toolbar itself is dragged.
                    message.Result=new IntPtr(HTCLIENT);return;
                }
            }
        }
        if(message.Msg==WM_ENTERSIZEMOVE && TopLevel){
            // WM_ENTERSIZEMOVE covers both move and resize. Keep the existing
            // snap relationship until WM_MOVING proves this is a move; WM_SIZING
            // marks resize gestures and keeps the window attached.
            nativeWindowMoveActive=false;
            pendingSnap=null;draggingBounds=Bounds;dragStartBounds=Bounds;
            HideSnapGhost();
        }
        if(message.Msg==WM_MOVING && TopLevel &&
           WindowState==FormWindowState.Normal && message.LParam!=IntPtr.Zero){
            if(!nativeWindowMoveActive){
                nativeWindowMoveActive=true;nativeResizeActive=false;
                // Native toolbar dragging also moves its attached windows in
                // one frozen batch. Suppress LocationChanged follow-up while
                // Windows is issuing WM_MOVING, or both paths move the group.
                movingSnapGroupAsUnit=true;
                draggingWindow=this;draggingBounds=Bounds;dragStartBounds=Bounds;pendingSnap=null;
                detachedFrom=attachedTo;clearedOldAnchor=false;
                // Freeze the group before Windows starts moving this window.
                manualDragGroupLocations=new Dictionary<ForgeWindow,Rectangle>();
                foreach(ForgeWindow member in SnapGroup(this))manualDragGroupLocations[member]=member.Bounds;
                activeSnapGroupSnapshot=manualDragGroupLocations;
                // Detach only after a real move message arrives; resizing must
                // not drop the snap link or trigger a snap preview on release.
                attachedTo=null;ownEdge=null;targetEdge=null;
                HideSnapGhost();InvalidateAllNodeFrames();
            }
            // A ghost previews the destination. Do not mutate Windows' moving
            // rectangle: the real window stays under the user's cursor.
            NativeRect rectangle=(NativeRect)Marshal.PtrToStructure(message.LParam,typeof(NativeRect));
            Rectangle proposed=rectangle.Bounds;
            draggingBounds=proposed;
            // Move the frozen group with the dragged window, without letting
            // members repaint or re-derive their own positions mid-drag.
            if(manualDragGroupLocations!=null){
                Point delta=new Point(proposed.X-dragStartBounds.X,proposed.Y-dragStartBounds.Y);
                MoveSnapGroupBatch(manualDragGroupLocations,delta,this,true);
            }
            UpdateDetachClearance(proposed);
            pendingSnap=FindSnapCandidate(proposed,SnapReach);
            ShowSnapGhost(pendingSnap,proposed.Size);
            InvalidateAllNodeFrames();
        }
        base.WndProc(ref message);
        if(message.Msg==WM_EXITSIZEMOVE){
            HideSnapGhost();
            if(nativeResizeActive){
                // A resize preserves the snap relationship; only actual
                // WM_MOVING traffic detaches a window from its group.
                nativeResizeActive=false;nativeWindowMoveActive=false;pendingSnap=null;
                // Finish toolbar resizing with an authoritative group reflow.
                // Release native group-motion suppression first: the reflow
                // helper intentionally refuses to run during a batch move.
                movingSnapGroupAsUnit=false;
                ReflowResizeSnapGroup();
                foreach(ForgeWindow member in SnapGroup(this))member.HideResizeCover();
                PersistWindowLayout();InvalidateAllNodeFrames();UpdateWorkshopBar();
            }else if(nativeWindowMoveActive){
                // Commit the SAME target that was shown in the translucent preview.
                // Release-time re-search previously jumped to another node, or missed.
                if(WindowState==FormWindowState.Normal)TryDockAfterDrag(pendingSnap);
                pendingSnap=null;detachedFrom=null;clearedOldAnchor=false;nativeWindowMoveActive=false;
                if(draggingWindow==this)draggingWindow=null;
                RefreshSnapGroupVisual(this);
                InvalidateAllNodeFrames();UpdateWorkshopBar();
            }
            movingSnapGroupAsUnit=false;
        }
    }
    protected override void OnFormClosed(FormClosedEventArgs e)
    {
        if(manualWindowDrag)movingSnapGroupAsUnit=false;
        activeSnapGroupSnapshot=null;
        manualWindowDrag=false;manualDragGroupLocations=null;manualDragRoot=null;
        if(draggingWindow==this){draggingWindow=null;pendingSnap=null;HideSnapGhost();}
        base.OnFormClosed(e);
    }
    private static IEnumerable<ForgeWindow> AllFloatingWindows()
    {
        if(mainWindow!=null&&!mainWindow.IsDisposed)yield return mainWindow;
        foreach(var entry in workshops){
            ForgeWindow window=entry.Value;
            if(window!=null&&!window.IsDisposed&&window.TopLevel)
                yield return window;
        }
    }
    private static IEnumerable<ForgeWindow> AllForgeWindows()
    {
        foreach(var item in workshops){
            ForgeWindow window=item.Value;
            if(window!=null&&!window.IsDisposed)yield return window;
        }
        if(mainWindow!=null&&!mainWindow.IsDisposed)yield return mainWindow;
    }
    private static ForgeWindow FindLayoutWindow(string key)
    {
        if(String.IsNullOrEmpty(key))return null;
        if(key=="main")return mainWindow;
        ForgeWindow match;
        return workshops.TryGetValue(key,out match)&&!match.IsDisposed?match:null;
    }
    // A Tools/sidebar window is always the receiving snap surface. Screen
    // area only breaks ties between windows of the same navigation priority.
    // Keep this pure so the shipped Windows host can test it through reflection.
    private static int SnapReceiverPriority(string key)
    {
        if(key=="sidebar-main")return 2;
        if(key!=null&&key.StartsWith("sidebar-",StringComparison.Ordinal))return 1;
        return 0;
    }
    private static bool IsToolbarWindow(string key)
    {
        return key!=null&&key.StartsWith("sidebar-",StringComparison.Ordinal);
    }
    private static HashSet<ForgeWindow> SnapGroup(ForgeWindow seed)
    {
        var group=new HashSet<ForgeWindow>();
        if(seed==null||seed.IsDisposed)return group;
        var pending=new Queue<ForgeWindow>();pending.Enqueue(seed);group.Add(seed);
        while(pending.Count>0){
            ForgeWindow current=pending.Dequeue();
            foreach(ForgeWindow candidate in AllFloatingWindows()){
                if(candidate==current||candidate.IsDisposed||group.Contains(candidate))continue;
                if(candidate.attachedTo==current.LayoutId||current.attachedTo==candidate.LayoutId){
                    group.Add(candidate);pending.Enqueue(candidate);
                }
            }
        }
        return group;
    }
    private static HashSet<ForgeWindow> SnapSubtree(ForgeWindow seed)
    {
        var branch=new HashSet<ForgeWindow>();
        if(seed==null||seed.IsDisposed)return branch;
        var pending=new Queue<ForgeWindow>();pending.Enqueue(seed);branch.Add(seed);
        while(pending.Count>0){
            ForgeWindow current=pending.Dequeue();
            foreach(ForgeWindow child in AllFloatingWindows()){
                if(child.IsDisposed||branch.Contains(child)||child.attachedTo!=current.LayoutId)continue;
                branch.Add(child);pending.Enqueue(child);
            }
        }
        return branch;
    }
    private static bool IsSnappedWindow(ForgeWindow window)
    {
        if(window==null)return false;
        if(!String.IsNullOrEmpty(window.attachedTo))return true;
        return AllFloatingWindows().Any(candidate=>candidate!=window&&
            candidate.attachedTo==window.LayoutId&&!candidate.IsDisposed);
    }
    private static bool InSameSnapGroup(ForgeWindow one,ForgeWindow two)
    {
        return one!=null&&two!=null&&SnapGroup(one).Contains(two);
    }
    private static ForgeWindow SnapGroupAnchor(ForgeWindow seed)
    {
        HashSet<ForgeWindow> group=SnapGroup(seed);
        foreach(ForgeWindow member in group){
            ForgeWindow parent=String.IsNullOrEmpty(member.attachedTo)?null:
                FindLayoutWindow(member.attachedTo);
            if(parent==null||!group.Contains(parent))return member;
        }
        return seed;
    }
    private static void MinimizeSnapGroup(ForgeWindow seed)
    {
        HashSet<ForgeWindow> group=SnapGroup(seed);
        AnimateMinimize(group);
        // Leave the toolbar as the group's visible taskbar restore point; hide
        // its snapped peers first so Windows cannot lose the only taskbar entry.
        foreach(ForgeWindow member in group)
            if(member!=seed&&!member.IsDisposed&&member.Visible)member.WindowState=FormWindowState.Minimized;
        if(seed!=null&&!seed.IsDisposed){
            if(IsToolbarWindow(seed.LayoutId))seed.ShowInTaskbar=true;
            seed.WindowState=FormWindowState.Minimized;
        }
    }
    private static Point UnsnapPosition(ForgeWindow child,ForgeWindow parent,string own,string target)
    {
        Point point=child.Location;
        if(parent==null)return point;
        if(own=="left"&&target=="right")point.X=parent.Right+UnsnapOffset;
        else if(own=="right"&&target=="left")point.X=parent.Left-child.Width-UnsnapOffset;
        else if(own=="top"&&target=="bottom")point.Y=parent.Bottom+UnsnapOffset;
        else if(own=="bottom"&&target=="top")point.Y=parent.Top-child.Height-UnsnapOffset;
        // Always land fully inside a connected work area. Returning the raw
        // offset near a screen edge used to push the window off-screen, where
        // it looked like the unsnapped window had disappeared.
        Rectangle area=Screen.FromRectangle(parent.Bounds).WorkingArea;
        Rectangle rect=new Rectangle(point,child.Size);
        if(rect.Width>area.Width)rect.Width=area.Width;
        if(rect.Height>area.Height)rect.Height=area.Height;
        rect.X=Math.Max(area.Left,Math.Min(rect.X,area.Right-rect.Width));
        rect.Y=Math.Max(area.Top,Math.Min(rect.Y,area.Bottom-rect.Height));
        return rect.Location;
    }
    // Detach exactly one window. Windows that were attached to it stay in the
    // toolbar group by re-attaching to its former parent in the same place.
    private static void DetachSnapWindow(ForgeWindow child,ForgeWindow parent)
    {
        string own=child.ownEdge,target=child.targetEdge;
        Point destination=UnsnapPosition(child,parent,own,target);
        ForgeWindow[] children=AllFloatingWindows().Where(member=>member.attachedTo==child.LayoutId).ToArray();
        movingAttached=true;
        try{
            if(parent!=null)
                foreach(ForgeWindow grandchild in children)ReattachToParent(grandchild,parent);
            child.attachedTo=null;child.ownEdge=null;child.targetEdge=null;
            child.ownNodeRatio=0;child.targetNodeRatio=0;
            child.Bounds=new Rectangle(destination,child.Size);
        }finally{movingAttached=false;}
    }
    private static void ReattachToParent(ForgeWindow child,ForgeWindow parent)
    {
        bool vertical=child.ownEdge=="left"||child.ownEdge=="right";
        string own=child.ownEdge,target;
        if(own=="left")target="right";
        else if(own=="right")target="left";
        else if(own=="top")target="bottom";
        else {own="top";target="bottom";}
        child.attachedTo=parent.LayoutId;child.ownEdge=own;child.targetEdge=target;
        child.bottomNodeOffset=own=="top"&&target=="bottom"
            ?BottomSnapNodeOffset(child.Left,parent.Left):0;
        double ratio=vertical
            ? (child.Top-parent.Top)/(double)Math.Max(1,parent.Height)
            : (child.Left-parent.Left)/(double)Math.Max(1,parent.Width);
        ratio=Math.Max(0.0,Math.Min(1.0,ratio));
        child.ownNodeRatio=ratio;child.targetNodeRatio=ratio;
        child.toolbarNodeOffset=(int)Math.Round((vertical?parent.Height:parent.Width)*ratio);
        child.nodeSteps=StepsFrom(vertical?child.Top:child.Left,vertical?parent.Top:parent.Left);
    }
    private static void UnsnapWindow(ForgeWindow window)
    {
        if(window==null||window.IsDisposed||!IsSnappedWindow(window))return;
        ForgeWindow parent=String.IsNullOrEmpty(window.attachedTo)?null:
            FindLayoutWindow(window.attachedTo);
        Point destination=UnsnapPosition(window,parent,window.ownEdge,window.targetEdge);
        int dx=destination.X-window.Left,dy=destination.Y-window.Top;
        // Unsnap the complete branch, not just the selected pane. Translating
        // it as a unit preserves the compact layout it had before detaching.
        HashSet<ForgeWindow> branch=SnapSubtree(window);
        Rectangle branchBounds=Rectangle.Empty;
        foreach(ForgeWindow member in branch){
            Rectangle bounds=member.WindowState==FormWindowState.Normal?member.Bounds:member.RestoreBounds;
            branchBounds=branchBounds.IsEmpty?bounds:Rectangle.Union(branchBounds,bounds);
        }
        Rectangle workArea=Screen.FromControl(parent??window).WorkingArea;
        if(!branchBounds.IsEmpty&&branchBounds.Width<=workArea.Width&&branchBounds.Height<=workArea.Height){
            dx=Math.Max(workArea.Left-branchBounds.Left,Math.Min(dx,workArea.Right-branchBounds.Right));
            dy=Math.Max(workArea.Top-branchBounds.Top,Math.Min(dy,workArea.Bottom-branchBounds.Bottom));
        }
        // Orange where the branch is and where it goes, before it moves.
        var going=new List<Rectangle>();
        foreach(ForgeWindow member in branch)
            if(!member.IsDisposed&&member.Visible&&member.WindowState==FormWindowState.Normal)
                going.Add(new Rectangle(member.Left+dx,member.Top+dy,member.Width,member.Height));
        var wipeBefore=CaptureForSnapWipe(branch,branch,going);
        snapFreezeSplit=true;
        movingAttached=true;
        try{
            foreach(ForgeWindow member in branch){
                member.attachedTo=null;member.ownEdge=null;member.targetEdge=null;
                member.ownNodeRatio=0;member.targetNodeRatio=0;member.nodeSteps=0;
                member.toolbarNodeOffset=0;
                if(member.WindowState==FormWindowState.Normal)
                    member.Location=new Point(member.Left+dx,member.Top+dy);
            }
        }finally{movingAttached=false;}
        // Reset transient snap/drag state so every detached member is an
        // independent floating window again.
        movingSnapGroupAsUnit=false;
        activeSnapGroupSnapshot=null;draggingWindow=null;HideSnapGhost();
        foreach(ForgeWindow member in AllFloatingWindows()){
            member.pendingSnap=null;member.detachedFrom=null;member.clearedOldAnchor=false;
            member.manualWindowDrag=false;member.manualDragGroupLocations=null;member.manualDragRoot=null;
            member.nativeResizeActive=false;member.nativeWindowMoveActive=false;
            member.dragStartBounds=member.Bounds;
        }
        foreach(ForgeWindow member in branch)
            if(member!=null&&!member.IsDisposed)RefreshSnapGroupVisual(member);
        if(!window.IsDisposed){
            if(window.WindowState==FormWindowState.Minimized)window.WindowState=FormWindowState.Normal;
            window.Show();window.BringToFront();window.Activate();
        }
        PersistWindowLayout();UpdateWorkshopBar();InvalidateAllNodeFrames();
        RunSnapWipe(wipeBefore);
    }
    private static ForgeWindow ToolbarForGroup(ForgeWindow window)
    {
        ForgeWindow root=SidebarGroupRoot(window);
        return root!=null&&IsToolbarWindow(root.LayoutId)?root:null;
    }
    private static bool IsHorizontalToolbarMember(ForgeWindow window,ForgeWindow toolbar)
    {
        if(window==null||toolbar==null)return false;
        var seen=new HashSet<string>();
        ForgeWindow current=window;
        while(current!=null&&current!=toolbar&&seen.Add(current.LayoutId)){
            if(current.ownEdge!="left"&&current.ownEdge!="right")return false;
            if(String.IsNullOrEmpty(current.attachedTo))return false;
            current=FindLayoutWindow(current.attachedTo);
        }
        return current==toolbar;
    }
    private static bool IsBelowToolbarMember(ForgeWindow window,ForgeWindow toolbar)
    {
        if(window==null||toolbar==null||window==toolbar)return false;
        var seen=new HashSet<string>();
        ForgeWindow current=window;
        bool below=false;
        while(current!=null&&seen.Add(current.LayoutId)&&!String.IsNullOrEmpty(current.attachedTo)){
            if(current.ownEdge=="top"&&current.targetEdge=="bottom")below=true;
            ForgeWindow parent=FindLayoutWindow(current.attachedTo);
            if(parent==null)return false;
            if(parent==toolbar)return below;
            current=parent;
        }
        return false;
    }
    private static bool IsTopmostToolbarRowMember(ForgeWindow window,ForgeWindow toolbar)
    {
        return IsHorizontalToolbarMember(window,toolbar)&&!IsBelowToolbarMember(window,toolbar);
    }
    // The first pane of the second row is the leftmost window snapped below
    // the toolbar's row. Its left resize bar is the second row's left
    // boundary: dragging it would break the row's alignment with the
    // toolbar's left edge, so that bar stays inert for that pane. Its right,
    // and outside bars keep resizing normally. Pure so the shipped Windows
    // host can test it through reflection.
    private static bool IsLeftmostSecondRowMember(ForgeWindow window)
    {
        if(window==null||window.IsDisposed)return false;
        ForgeWindow toolbar=ToolbarForGroup(window);
        if(toolbar==null||!IsBelowToolbarMember(window,toolbar))return false;
        foreach(ForgeWindow member in SnapGroup(toolbar)){
            if(member==window||member==null||member.IsDisposed||
               !IsBelowToolbarMember(member,toolbar))continue;
            if(member.Left<window.Left)return false;
        }
        return true;
    }
    // Windows snapped below another window respect the width of the widest
    // window in the whole group when they are resized, not just their parent.
    private static int MaxGroupWindowWidth(ForgeWindow window)
    {
        // The width of the whole snap-group row: a window hanging below the
        // row may span across beneath every top window, so its width cap is
        // the combined extent, not the widest single member.
        if(window==null)return 0;
        int left=window.Left,right=window.Right;
        foreach(ForgeWindow member in SnapGroup(window)){
            if(member==null||member.IsDisposed)continue;
            left=Math.Min(left,member.Left);
            right=Math.Max(right,member.Right);
        }
        return Math.Max(0,right-left);
    }
    private static bool IsTopSizingEdge(int edge)
    {
        return edge==WMSZ_TOP||edge==WMSZ_TOPLEFT||edge==WMSZ_TOPRIGHT;
    }
    private static bool IsBottomSizingEdge(int edge)
    {
        return edge==WMSZ_BOTTOM||edge==WMSZ_BOTTOMLEFT||edge==WMSZ_BOTTOMRIGHT;
    }
    private static bool IsLeftSizingEdge(int edge)
    {
        return edge==WMSZ_LEFT||edge==WMSZ_TOPLEFT||edge==WMSZ_BOTTOMLEFT;
    }
    private static bool IsRightSizingEdge(int edge)
    {
        return edge==WMSZ_RIGHT||edge==WMSZ_TOPRIGHT||edge==WMSZ_BOTTOMRIGHT;
    }
    private static Rectangle ConstrainResizeToArea(Rectangle proposed,Rectangle current,
        int edge,Rectangle area,Size minimum)
    {
        if(area.Width<=0||area.Height<=0)return current;
        int left=proposed.Left,right=proposed.Right,top=proposed.Top,bottom=proposed.Bottom;
        ConstrainResizeAxis(ref left,ref right,current.Left,current.Right,
            IsLeftSizingEdge(edge),IsRightSizingEdge(edge),area.Left,area.Right,minimum.Width);
        ConstrainResizeAxis(ref top,ref bottom,current.Top,current.Bottom,
            IsTopSizingEdge(edge),IsBottomSizingEdge(edge),area.Top,area.Bottom,minimum.Height);
        return Rectangle.FromLTRB(left,top,right,bottom);
    }
    private static void ConstrainResizeAxis(ref int start,ref int end,int currentStart,
        int currentEnd,bool resizeStart,bool resizeEnd,int areaStart,int areaEnd,int minimum)
    {
        int extent=Math.Max(0,areaEnd-areaStart);
        if(extent==0){start=areaStart;end=areaEnd;return;}
        int minExtent=Math.Min(Math.Max(1,minimum),extent);
        if(resizeStart){
            end=Math.Max(areaStart+minExtent,Math.Min(currentEnd,areaEnd));
            start=Math.Max(areaStart,Math.Min(start,end-minExtent));
        }else if(resizeEnd){
            start=Math.Max(areaStart,Math.Min(currentStart,areaEnd-minExtent));
            end=Math.Min(areaEnd,Math.Max(end,start+minExtent));
        }else{
            int size=Math.Max(minExtent,Math.Min(currentEnd-currentStart,extent));
            start=Math.Max(areaStart,Math.Min(currentStart,areaEnd-size));
            end=start+size;
        }
    }
    private static void PreviewPushChain(ForgeWindow toolbar,ForgeWindow pusher,int pusherRight)
    {
        Rectangle pb=pusher.Bounds;
        if(pusherRight<=pb.Right)return;
        foreach(ForgeWindow next in SnapGroup(toolbar)){
            if(next==pusher||next.IsDisposed||!next.Visible||next.WindowState!=FormWindowState.Normal)continue;
            if(previewPeerBounds.ContainsKey(next))continue;
            Rectangle b=next.Bounds;
            if(Math.Abs(b.Left-pb.Right)>2||b.Bottom<=pb.Top||b.Top>=pb.Bottom)continue;
            int room=Math.Max(b.Right,SpanWorkArea(b).Right);
            int left=Math.Min(pusherRight,room-1);
            int right=Math.Min(left+b.Width,room);
            Rectangle at=new Rectangle(left,b.Top,Math.Max(1,right-left),b.Height);
            previewPeerBounds[next]=at;
            PreviewPushChain(toolbar,next,at.Right);
        }
    }
    // The working area of every display a rectangle touches, as one: a
    // window across two screens is limited to (and its resize animation
    // covers) both, not just the one holding most of it.
    private static Rectangle SpanWorkArea(Rectangle r)
    {
        Rectangle span=Rectangle.Empty;
        foreach(Screen screen in Screen.AllScreens)
            if(screen.Bounds.IntersectsWith(r))span=span.IsEmpty?screen.WorkingArea:Rectangle.Union(span,screen.WorkingArea);
        return span.IsEmpty?Screen.FromRectangle(r).WorkingArea:span;
    }
    // A resize that leaves a window across two screens ends on one: the
    // screen holding most of it, shrunk to fit and moved onto it if needed.
    // (Windows snapped to others stay where the group puts them.)
    private Rectangle FitOneScreen(Rectangle r)
    {
        if(IsSnappedWindow(this))return r;
        Screen best=null;long most=-1;int touched=0;
        foreach(Screen screen in Screen.AllScreens){
            Rectangle i=Rectangle.Intersect(screen.Bounds,r);
            if(i.Width<=0||i.Height<=0)continue;
            touched++;long a=(long)i.Width*i.Height;
            if(a>most){most=a;best=screen;}
        }
        if(best==null||touched<2)return r;
        Rectangle w=best.WorkingArea;
        int width=Math.Max(MinimumSize.Width,Math.Min(r.Width,w.Width));
        int height=Math.Max(MinimumSize.Height,Math.Min(r.Height,w.Height));
        int x=Math.Max(w.Left,Math.Min(r.Left,w.Right-width));
        int y=Math.Max(w.Top,Math.Min(r.Top,w.Bottom-height));
        return new Rectangle(x,y,width,height);
    }
    private static Rectangle PushedPeerBounds(ForgeWindow peer,int boundary,bool rightEdge,bool push)
    {
        Rectangle b=peer.Bounds;
        if(!rightEdge)return new Rectangle(b.Left,b.Top,boundary-b.Left,b.Height);
        if(!push)return new Rectangle(boundary,b.Top,b.Right-boundary,b.Height);
        int room=Math.Max(b.Right,SpanWorkArea(b).Right);
        int right=Math.Min(boundary+b.Width,room);
        return new Rectangle(boundary,b.Top,Math.Max(1,right-boundary),b.Height);
    }
    private void ResizeHorizontalNeighbor(ref NativeRect rect,bool rightEdge,ForgeWindow toolbar)
    {
        int oldBoundary=rightEdge?Bounds.Right:Bounds.Left;
        int requested=rightEdge?rect.Right:rect.Left;
        if(oldBoundary==requested)return;
        ForgeWindow[] peers=SnapGroup(toolbar).Where(item=>item!=this&&
            !item.IsDisposed&&item.Visible&&item.WindowState==FormWindowState.Normal&&
            (rightEdge?Math.Abs(item.Left-oldBoundary)<=2:Math.Abs(item.Right-oldBoundary)<=2)&&
            item.Bottom>Bounds.Top&&item.Top<Bounds.Bottom).ToArray();
        if(peers.Length==0)return;
        // A snapped child may be wider than this pane. Its width must never
        // widen this pane, so only the pane's own minimum applies.
        int ownMin=Math.Max(1,MinimumSize.Width);
        int ownMax=MaximumSize.Width>0?MaximumSize.Width:NoSizeLimit;
        int lower=rightEdge?Bounds.Left+ownMin:Bounds.Right-ownMax;
        int upper=rightEdge?Bounds.Left+ownMax:Bounds.Right-ownMin;
        // Growing to the right pushes the neighbours along (they keep their
        // width) as far as the screen allows; past that they get narrower.
        bool push=rightEdge&&requested>oldBoundary;
        foreach(ForgeWindow peer in peers){
            int peerMin=Math.Max(1,peer.MinimumSize.Width);
            int peerMax=peer.MaximumSize.Width>0?peer.MaximumSize.Width:NoSizeLimit;
            int room=push?Math.Max(peer.Right,SpanWorkArea(peer.Bounds).Right):peer.Right;
            lower=Math.Max(lower,rightEdge?peer.Right-peerMax:peer.Left+peerMin);
            upper=Math.Min(upper,rightEdge?room-peerMin:peer.Left+peerMax);
        }
        if(lower>upper)return;
        int boundary=Math.Max(lower,Math.Min(requested,upper));
        if(rightEdge)rect.Right=boundary;else rect.Left=boundary;
        // Drag preview: only the limit, plus where each neighbour would go;
        // the real windows stay put until release (no live repaint).
        if(constrainPreviewOnly){
            foreach(ForgeWindow peer in peers){
                Rectangle at=PushedPeerBounds(peer,boundary,rightEdge,push);
                previewPeerBounds[peer]=at;
                // Windows snapped further along to the right are pushed too.
                if(push)PreviewPushChain(toolbar,peer,at.Right);
            }
            return;
        }
        movingAttached=true;
        try{
            foreach(ForgeWindow peer in peers)peer.Bounds=PushedPeerBounds(peer,boundary,rightEdge,push);
        }finally{movingAttached=false;}
        foreach(ForgeWindow peer in peers)FollowConnectedWindows(peer);
    }
    private void ResizeToolbarAlignedPeers(ref NativeRect rect,int edge,ForgeWindow toolbar)
    {
        bool topEdge=IsTopSizingEdge(edge);
        bool bottomEdge=IsBottomSizingEdge(edge);
        if(!topEdge&&!bottomEdge)return;
        int top=rect.Top,bottom=rect.Bottom;
        // Resizing the toolbar only carries panes whose bottom-left point is
        // connected to the toolbar's bottom-right point (a pane attached to
        // the toolbar's right edge and flush with its bottom). Panes hanging
        // at other nodes keep their own height: they reposition with their
        // attachment, they are not resized.
        ForgeWindow[] peers=SnapGroup(toolbar).Where(item=>item!=this&&item!=toolbar&&
            !item.IsDisposed&&item.Visible&&item.WindowState==FormWindowState.Normal&&
            IsHorizontalToolbarMember(item,toolbar)&&
            Math.Abs(item.Bottom-toolbar.Bottom)<=2&&
            Math.Abs(item.Left-toolbar.Right)<=2).ToArray();
        movingAttached=true;
        try{
            int length=bottom-top;
            foreach(ForgeWindow peer in peers){
                // A flush-connected pane shares the toolbar's vertical span:
                // resizing the toolbar resizes it, within its own configured
                // limits if the toolbar cannot fit its exact height.
                int maximum=peer.MaximumSize.Height>0?peer.MaximumSize.Height:NoSizeLimit;
                int targetHeight=Math.Max(peer.MinimumSize.Height,Math.Min(length,maximum));
                int movingOffset=(int)Math.Round(targetHeight*peer.ownNodeRatio);
                int y=top+peer.toolbarNodeOffset-movingOffset;
                // The toolbar node selected at snap time is authoritative;
                // don't clamp a resized pane onto a different toolbar node.
                y=Math.Max(Screen.FromControl(toolbar).WorkingArea.Top-targetHeight,
                    Math.Min(y,Screen.FromControl(toolbar).WorkingArea.Bottom));
                Rectangle peerBounds=new Rectangle(peer.Left,y,peer.Width,targetHeight);
                if(constrainPreviewOnly){if(peer.Bounds!=peerBounds)previewPeerBounds[peer]=peerBounds;continue;}
                if(peer.Bounds!=peerBounds)peer.Bounds=peerBounds;
            }
        }finally{movingAttached=false;}
        if(constrainPreviewOnly){
            // Windows that only follow their attachment (not resized) are
            // shown where they will go too, so the drag preview already has
            // their pushed look (orange) and the release continues from it.
            var placed=new Dictionary<ForgeWindow,Rectangle>();
            placed[toolbar]=new Rectangle(rect.Left,rect.Top,rect.Right-rect.Left,rect.Bottom-rect.Top);
            foreach(ForgeWindow peer in peers)
                placed[peer]=previewPeerBounds.ContainsKey(peer)?previewPeerBounds[peer]:peer.Bounds;
            var visited=new HashSet<string>();
            PreviewFollow(toolbar,placed,visited,toolbar);
            foreach(ForgeWindow peer in peers)PreviewFollow(peer,placed,visited,toolbar);
            foreach(var entry in placed)
                if(entry.Key!=toolbar&&!entry.Key.IsDisposed&&entry.Key.Bounds!=entry.Value&&!previewPeerBounds.ContainsKey(entry.Key))
                    previewPeerBounds[entry.Key]=entry.Value;
            return;
        }
        foreach(ForgeWindow peer in peers)FollowConnectedWindows(peer);
        // Windows snapped to other windows respect the toolbar length as
        // well: after the reflow, every stacked descendant fits the new
        // length whenever it can keep its minimum height.
        foreach(ForgeWindow member in SnapGroup(toolbar).Where(peer=>peer!=toolbar&&
            !IsHorizontalToolbarMember(peer,toolbar)&&!peer.IsDisposed&&peer.Visible&&
            peer.WindowState==FormWindowState.Normal).OrderBy(peer=>peer.Top)){
            int room=bottom-member.Top;
            if(member.Height>room&&room>=member.MinimumSize.Height)member.Height=room;
        }
    }
    private void ResizeVerticalNeighbor(ref NativeRect rect,bool bottomEdge,ForgeWindow toolbar)
    {
        int oldBoundary=bottomEdge?Bounds.Bottom:Bounds.Top;
        int requested=bottomEdge?rect.Bottom:rect.Top;
        if(oldBoundary==requested)return;
        ForgeWindow[] peers=SnapGroup(toolbar).Where(item=>item!=this&&
            !item.IsDisposed&&item.Visible&&item.WindowState==FormWindowState.Normal&&
            (bottomEdge?Math.Abs(item.Top-oldBoundary)<=2:Math.Abs(item.Bottom-oldBoundary)<=2)&&
            item.Right>Bounds.Left&&item.Left<Bounds.Right).ToArray();
        if(peers.Length==0)return;
        int ownMin=Math.Max(MinimumSize.Height,1);
        int ownMax=MaximumSize.Height>0?MaximumSize.Height:NoSizeLimit;
        int lower=bottomEdge?Bounds.Top+ownMin:Bounds.Bottom-ownMax;
        int upper=bottomEdge?Bounds.Top+ownMax:Bounds.Bottom-ownMin;
        foreach(ForgeWindow peer in peers){
            int peerMin=Math.Max(peer.MinimumSize.Height,1);
            int peerMax=peer.MaximumSize.Height>0?peer.MaximumSize.Height:NoSizeLimit;
            lower=Math.Max(lower,bottomEdge?peer.Bottom-peerMax:peer.Top+peerMin);
            upper=Math.Min(upper,bottomEdge?peer.Bottom-peerMin:peer.Top+peerMax);
        }
        if(lower>upper)return;
        int boundary=Math.Max(lower,Math.Min(requested,upper));
        if(bottomEdge)rect.Bottom=boundary;else rect.Top=boundary;
        if(constrainPreviewOnly){
            foreach(ForgeWindow peer in peers){
                Rectangle b=peer.Bounds;
                previewPeerBounds[peer]=bottomEdge?new Rectangle(b.Left,boundary,b.Width,peer.Bottom-boundary):
                    new Rectangle(b.Left,b.Top,b.Width,boundary-b.Top);
            }
            return;
        }
        movingAttached=true;
        try{
            foreach(ForgeWindow peer in peers){
                Rectangle bounds=peer.Bounds;
                if(bottomEdge)bounds=new Rectangle(bounds.Left,boundary,bounds.Width,peer.Bottom-boundary);
                else bounds=new Rectangle(bounds.Left,bounds.Top,bounds.Width,boundary-bounds.Top);
                peer.Bounds=bounds;
            }
        }finally{movingAttached=false;}
        foreach(ForgeWindow peer in peers)FollowConnectedWindows(peer);
    }
    private void ConstrainWindowPos(ref NativeWindowPos pos)
    {
        // A deliberate group translation moves every member with one shared
        // delta. Skip bounds clamping during its synchronous batch so children
        // are not pinned to the toolbar's old position mid-move.
        if(movingAttached)return;
        ForgeWindow toolbar=ToolbarForGroup(this);
        if(toolbar==null||this==toolbar)return;
        bool horizontal=IsHorizontalToolbarMember(this,toolbar);
        bool below=IsBelowToolbarMember(this,toolbar);
        if(!horizontal&&!below)return;
        bool noMove=(pos.Flags&SWP_NOMOVE)!=0,noSize=(pos.Flags&SWP_NOSIZE)!=0;
        int requestedTop=noMove?Top:pos.Y;
        int requestedHeight=noSize?Height:pos.Height;
        int requestedWidth=noSize?Width:pos.Width;
        int width=requestedWidth;
        int top,height;
        if(horizontal){
            int workBottom=Screen.FromControl(this).WorkingArea.Bottom;
            height=Math.Min(requestedHeight,Math.Max(0,workBottom-toolbar.Top));
            top=Math.Max(toolbar.Top,Math.Min(requestedTop,workBottom-height));
        }else{
            ForgeWindow parent=FindLayoutWindow(attachedTo);
            top=Math.Max(parent==null?toolbar.Bottom:parent.Bottom,requestedTop);
            height=Math.Min(requestedHeight,Math.Max(0,Screen.FromControl(this).WorkingArea.Bottom-top));
            NativeRect proposed=new NativeRect();
            int originalLeft=noMove?Left:pos.X;
            proposed.Left=originalLeft;proposed.Top=top;
            proposed.Right=proposed.Left+width;proposed.Bottom=top+height;
            bool resizingWidth=!noSize&&requestedWidth!=Width;
            int edge=resizingWidth&&!noMove&&pos.X!=Left?WMSZ_LEFT:
                resizingWidth?WMSZ_RIGHT:0;
            ConstrainBelowHorizontalBounds(ref proposed,edge,toolbar);
            if(proposed.Left!=originalLeft){pos.X=proposed.Left;pos.Flags&=~SWP_NOMOVE;}
            width=proposed.Right-proposed.Left;
        }
        if(top!=requestedTop){pos.Y=top;pos.Flags&=~SWP_NOMOVE;}
        if(height!=requestedHeight){pos.Height=height;pos.Flags&=~SWP_NOSIZE;}
        if(width!=requestedWidth){pos.Width=width;pos.Flags&=~SWP_NOSIZE;}
    }
    private void ConstrainSnappedSizing(ref NativeRect rect,int edge)
    {
        ForgeWindow toolbar=ToolbarForGroup(this);
        if(toolbar==null)return;
        bool horizontal=IsHorizontalToolbarMember(this,toolbar);
        bool below=IsBelowToolbarMember(this,toolbar);
        if(!horizontal&&!below)return;
        int height=rect.Bottom-rect.Top;
        // Resize edges that meet another window's edge resize both windows
        // together, including the toolbar side of the shared edge.
        if(IsLeftSizingEdge(edge))ResizeHorizontalNeighbor(ref rect,false,toolbar);
        else if(IsRightSizingEdge(edge))ResizeHorizontalNeighbor(ref rect,true,toolbar);
        if(IsTopSizingEdge(edge))ResizeVerticalNeighbor(ref rect,false,toolbar);
        else if(IsBottomSizingEdge(edge))ResizeVerticalNeighbor(ref rect,true,toolbar);
        if(this==toolbar){
            int minimum=MinimumSize.Height;
            foreach(ForgeWindow peer in SnapGroup(toolbar))
                if(peer!=this&&!peer.IsDisposed&&IsHorizontalToolbarMember(peer,toolbar))
                    minimum=Math.Max(minimum,peer.MinimumSize.Height);
            if(height<minimum){
                if(IsTopSizingEdge(edge))rect.Top=rect.Bottom-minimum;
                else if(IsBottomSizingEdge(edge))rect.Bottom=rect.Top+minimum;
            }
            ResizeToolbarAlignedPeers(ref rect,edge,toolbar);
            return;
        }
        if(below&&!horizontal){
            // WM_SIZING supplies screen coordinates. Clamp the dragged edge
            // between its parent's bottom and the toolbar's bottom.
            ForgeWindow parent=String.IsNullOrEmpty(attachedTo)?null:FindLayoutWindow(attachedTo);
            int limitTop=parent!=null?parent.Bottom:toolbar.Bottom;
            rect.Top=Math.Max(rect.Top,limitTop);
            // Windows snapped below another pane live in the band ending at the
            // toolbar's bottom and may never resize over the toolbar's length;
            // windows snapped under the toolbar itself hang below it.
            if(rect.Top<toolbar.Bottom)rect.Bottom=Math.Min(rect.Bottom,toolbar.Bottom);
            if(IsBottomSizingEdge(edge))
                foreach(ForgeWindow child in AllFloatingWindows())
                    if(child!=this&&!child.IsDisposed&&child.attachedTo==LayoutId&&
                       child.ownEdge=="top"&&child.targetEdge=="bottom")
                        rect.Bottom=Math.Min(rect.Bottom,child.Top);
            if(rect.Bottom<rect.Top)rect.Top=rect.Bottom;
            ConstrainBelowHorizontalBounds(ref rect,edge,toolbar);
        }else if(horizontal){
            // Shared side edges are moved with their neighboring pane above;
            // other group members remain hard collision boundaries.
            foreach(ForgeWindow peer in SnapGroup(toolbar)){
                if(peer==this||peer.IsDisposed||!peer.Visible||
                   peer.Bottom<=rect.Top||peer.Top>=rect.Bottom)continue;
                // Every group member, the toolbar included, is a hard boundary
                // for the dragged edge too: a snapped window may never resize
                // over the toolbar or across a neighboring pane.
                if(peer.Left>=Bounds.Right)rect.Right=Math.Min(rect.Right,peer.Left);
                if(peer.Right<=Bounds.Left)rect.Left=Math.Max(rect.Left,peer.Right);
                if(IsBottomSizingEdge(edge)&&peer.Top>=Bounds.Bottom&&
                   peer.Left<rect.Right&&peer.Right>rect.Left)
                    rect.Bottom=Math.Min(rect.Bottom,peer.Top);
                if(IsTopSizingEdge(edge)&&peer.Bottom<=Bounds.Top&&
                   peer.Left<rect.Right&&peer.Right>rect.Left)
                    rect.Top=Math.Max(rect.Top,peer.Bottom);
            }
        }
        // A snapped pane's own top/bottom edge resizes only the pane itself:
        // it must never move the toolbar or the row's other panes. The
        // toolbar's length is owned by the toolbar, whose own grips still
        // reflow every aligned pane through ResizeToolbarAlignedPeers.
        // For non-below members, cap to toolbar bounds: a snapped window
        // respects the toolbar length while it is resized, so the row beside
        // the toolbar never grows past the toolbar's own length.
        if(!below){
            int limitTop=toolbar.Top,limitBottom=toolbar.Bottom;
            if(height>limitBottom-limitTop){rect.Top=limitTop;rect.Bottom=limitBottom;}
            if(rect.Top<limitTop){
                int oldHeight=rect.Bottom-rect.Top;rect.Top=limitTop;
                if(!IsTopSizingEdge(edge))rect.Bottom=Math.Min(limitBottom,limitTop+oldHeight);
            }
            if(rect.Bottom>limitBottom){
                int oldHeight=rect.Bottom-rect.Top;rect.Bottom=limitBottom;
                if(!IsBottomSizingEdge(edge))rect.Top=Math.Max(limitTop,limitBottom-oldHeight);
            }
        }
    }
    private void ConstrainBelowHorizontalBounds(ref NativeRect rect,int edge,ForgeWindow toolbar)
    {
        ForgeWindow parent=String.IsNullOrEmpty(attachedTo)?null:FindLayoutWindow(attachedTo);
        if(parent==null)return;
        int leftLimit=parent.Left,rightLimit=parent.Right;
        foreach(ForgeWindow member in SnapGroup(toolbar)){
            if(member==null||member.IsDisposed)continue;
            leftLimit=Math.Min(leftLimit,member.Left);
            rightLimit=Math.Max(rightLimit,member.Right);
        }
        foreach(ForgeWindow sibling in AllFloatingWindows()){
            if(sibling==this||sibling.IsDisposed||sibling.attachedTo!=parent.LayoutId||
               sibling.ownEdge!="left"&&sibling.ownEdge!="right")continue;
            leftLimit=Math.Min(leftLimit,sibling.Left);
            rightLimit=Math.Max(rightLimit,sibling.Right);
        }
        foreach(ForgeWindow peer in SnapGroup(toolbar)){
            if(peer==this||peer.IsDisposed||!peer.Visible||
               peer.Bottom<=rect.Top||peer.Top>=rect.Bottom)continue;
            if(peer.Right<=Bounds.Left)leftLimit=Math.Max(leftLimit,peer.Right);
            else if(peer.Left>=Bounds.Right)rightLimit=Math.Min(rightLimit,peer.Left);
        }
        int maxWidth=MaxGroupWindowWidth(toolbar);
        if(IsLeftSizingEdge(edge)){
            rect.Left=Math.Max(rect.Left,leftLimit);
            rect.Left=Math.Max(rect.Left,rect.Right-maxWidth);
        }else if(IsRightSizingEdge(edge)){
            rect.Right=Math.Min(rect.Right,rightLimit);
            rect.Right=Math.Min(rect.Right,rect.Left+maxWidth);
        }else{
            if(rect.Right-rect.Left>maxWidth)rect.Right=rect.Left+maxWidth;
            rect.Left=Math.Max(rect.Left,leftLimit);
            rect.Right=Math.Min(rect.Right,rightLimit);
        }
        if(rect.Right-rect.Left<MinimumSize.Width){
            // The native minimum size must not push the frame through a
            // neighbor when the remaining parent-row space is too narrow.
            rect.Left=Bounds.Left;rect.Right=Bounds.Right;
        }
        Rectangle resized=new Rectangle(rect.Left,rect.Top,
            Math.Max(0,rect.Right-rect.Left),Math.Max(0,rect.Bottom-rect.Top));
        foreach(ForgeWindow peer in SnapGroup(toolbar)){
            if(peer==this||peer.IsDisposed||!peer.Visible)continue;
            if(resized.IntersectsWith(peer.Bounds)){
                rect.Left=Bounds.Left;rect.Right=Bounds.Right;
                break;
            }
        }
    }
    private static void NormalizeSideBySideGroup(ForgeWindow seed)
    {
        HashSet<ForgeWindow> group=SnapGroup(seed);
        if(group.Count==0)return;
        movingAttached=true;
        try{
            foreach(ForgeWindow root in group.Where(window=>{
                ForgeWindow parent=String.IsNullOrEmpty(window.attachedTo)?null:
                    FindLayoutWindow(window.attachedTo);
                return parent==null||!group.Contains(parent);
            }))NormalizeSideBySideChildren(root,group,new HashSet<string>());
        }finally{movingAttached=false;}
    }
    private static void NormalizeSideBySideChildren(ForgeWindow source,HashSet<ForgeWindow> group,
        HashSet<string> visited)
    {
        if(source==null||!visited.Add(source.LayoutId))return;
        foreach(ForgeWindow child in group.Where(window=>window.attachedTo==source.LayoutId).ToArray()){
            bool vertical=child.ownEdge=="left"||child.ownEdge=="right";
            if(vertical&&!IsToolbarGroupMember(source)&&!IsToolbarGroupMember(child)){
                child.ownNodeRatio=1.0;child.targetNodeRatio=1.0;
                child.nodeSteps=StepsFrom(child.Top,source.Top);
                if(child.WindowState==FormWindowState.Normal)
                    child.Location=new Point(child.Left,source.Bottom-child.Height);
            }
            ForgeWindow toolbar=SidebarGroupRoot(source);
            if(toolbar!=null&&IsToolbarWindow(toolbar.LayoutId)&&
               IsHorizontalToolbarMember(child,toolbar)&&child.WindowState==FormWindowState.Normal){
                int top=Math.Max(toolbar.Top,Math.Min(child.Top,toolbar.Bottom-child.Height));
                child.Location=new Point(child.Left,top);
            }else if(toolbar!=null&&IsToolbarWindow(toolbar.LayoutId)&&
                     IsBelowToolbarMember(child,toolbar)&&child.WindowState==FormWindowState.Normal){
                int top=Math.Max(child.Top,source.Bottom);
                int remainingHeight=Math.Max(0,Screen.FromControl(child).WorkingArea.Bottom-top);
                // A restored snap can become impossible after the parent or
                // toolbar was resized. Never assign a size below MinimumSize:
                // detach that stale link and place the window in clear space.
                if(remainingHeight<child.MinimumSize.Height||source.Width<child.MinimumSize.Width){
                    child.attachedTo=null;child.ownEdge=null;child.targetEdge=null;
                    child.ownNodeRatio=0;child.targetNodeRatio=0;child.nodeSteps=0;
                    PlaceWorkshopInClearSpace(child);
                }else{
                    if(child.Height>remainingHeight)child.Height=remainingHeight;
                    int groupWidth=MaxGroupWindowWidth(source);
                    if(child.Width>groupWidth)child.Width=groupWidth;
                    int rowLeft=source.Left,rowRight=source.Right;
                    foreach(ForgeWindow member in SnapGroup(source)){
                        if(member==null||member.IsDisposed)continue;
                        rowLeft=Math.Min(rowLeft,member.Left);
                        rowRight=Math.Max(rowRight,member.Right);
                    }
                    child.Location=new Point(Math.Max(rowLeft,Math.Min(child.Left,
                        rowRight-child.Width)),top);
                }
            }
            NormalizeSideBySideChildren(child,group,visited);
        }
    }
    private static int StepsFrom(int desired,int origin)
    {
        return (int)Math.Round((desired-origin)/(double)NodeGrid,MidpointRounding.AwayFromZero);
    }
    // Which two edges are close enough to reveal the orange dots?
    private static bool FacingEdges(Rectangle self,Rectangle other,int reveal,
        out string own,out string target,out int distance)
    {
        own=null;target=null;distance=Int32.MaxValue;
        Rectangle crossing=Rectangle.Intersect(self,other);
        if(crossing.Width>reveal&&crossing.Height>reveal)return false;
        for(int axis=0;axis<4;axis++){
            bool vertical=axis<2;
            int gap=axis==0?Math.Abs(self.Left-other.Right):axis==1?Math.Abs(self.Right-other.Left):
                axis==2?Math.Abs(self.Top-other.Bottom):Math.Abs(self.Bottom-other.Top);
            if(gap>reveal)continue;
            int overlap=vertical?Math.Min(self.Bottom,other.Bottom)-Math.Max(self.Top,other.Top):
                Math.Min(self.Right,other.Right)-Math.Max(self.Left,other.Left);
            int smaller=vertical?Math.Min(self.Height,other.Height):Math.Min(self.Width,other.Width);
            if(overlap<Math.Min(30,smaller/3))continue;
            if(gap<distance){distance=gap;own=axis==0?"left":axis==1?"right":axis==2?"top":"bottom";
                target=axis==0?"right":axis==1?"left":axis==2?"bottom":"top";}
        }
        return own!=null;
    }
    // A single candidate calculation powers WM_MOVING, release-time
    // attachment and the snap preview. Edge proximity and perpendicular node
    // alignment are separate tolerances; a quarter-screen window may need a
    // short translation to meet the nearest unlocked node on a larger window.
    // This must also work when the window slides ALONG its previous anchor:
    // opposing edges stay near each other even after a long deliberate drag.
    // A pure geometry test makes the original-anchor re-arm rule verifiable.
    private static bool HasDraggedOneNode(Rectangle dragStart,Rectangle moving)
    {
        return Math.Abs(moving.Left-dragStart.Left)>=ReattachDragDistance ||
               Math.Abs(moving.Top-dragStart.Top)>=ReattachDragDistance;
    }
    private void UpdateDetachClearance(Rectangle moving)
    {
        if(clearedOldAnchor||detachedFrom==null)return;
        if(HasDraggedOneNode(dragStartBounds,moving)){
            clearedOldAnchor=true;
            return;
        }
        ForgeWindow anchor=FindLayoutWindow(detachedFrom);
        if(anchor==null||anchor.IsDisposed){clearedOldAnchor=true;return;}
        string mine,other;int gap;
        if(!FacingEdges(moving,anchor.Bounds,DetachClearance,out mine,out other,out gap))
            clearedOldAnchor=true;
    }
    // Any workshop attached (directly or indirectly) to a Tools sidebar is
    // part of that sidebar's snap body. Do not treat its members as unrelated
    // obstacles or allow a new window to overlap a member behind the target.
    private static ForgeWindow SidebarGroupRoot(ForgeWindow item)
    {
        var seen=new HashSet<string>();
        ForgeWindow root=null;
        while(item!=null&&!item.IsDisposed&&seen.Add(item.LayoutId)){
            if(SnapReceiverPriority(item.LayoutId)>0)root=item;
            if(String.IsNullOrEmpty(item.attachedTo))break;
            item=FindLayoutWindow(item.attachedTo);
        }
        return root;
    }
    private static int SnapPriorityForGroup(ForgeWindow item)
    {
        ForgeWindow root=SidebarGroupRoot(item);
        return Math.Max(SnapReceiverPriority(item.LayoutId),
            root==null?0:SnapReceiverPriority(root.LayoutId));
    }
    private static bool IsToolbarGroupMember(ForgeWindow item)
    {
        if(item==null)return false;
        if(IsToolbarWindow(item.LayoutId))return true;
        ForgeWindow root=SidebarGroupRoot(item);
        return root!=null&&IsToolbarWindow(root.LayoutId);
    }
    private static bool SameSidebarGroup(ForgeWindow one,ForgeWindow two)
    {
        ForgeWindow a=SidebarGroupRoot(one),b=SidebarGroupRoot(two);
        return a!=null&&b!=null&&a==b;
    }
    private static bool ClearOfReceiverGroup(Rectangle proposed,ForgeWindow incoming,ForgeWindow receiver)
    {
        ForgeWindow root=SidebarGroupRoot(receiver);
        if(root==null)return true;
        foreach(ForgeWindow member in AllFloatingWindows()){
            if(member==incoming||member==receiver||!member.Visible||member.IsDisposed)continue;
            if(SidebarGroupRoot(member)==root && proposed.IntersectsWith(member.Bounds))return false;
        }
        return true;
    }
    // Workshops attach at the toolbar's sides, or into adaptive, left-to-right
    // bottom slots whose widths match the other panes snapped to that parent.
    private SnapCandidate FindSnapCandidate(Rectangle moving,int reach)
    {
        SnapCandidate best=null;
        foreach(ForgeWindow toolbar in AllFloatingWindows()){
            if(toolbar==this||toolbar.IsDisposed||!toolbar.Visible||
               toolbar.WindowState!=FormWindowState.Normal||!IsToolbarWindow(toolbar.LayoutId))continue;
            if(CreatesAnchorCycle(toolbar))continue;
            Rectangle t=toolbar.Bounds;
            var slots=new List<SnapCandidate>();
            ForgeWindow primary=PrimaryToolbarPane(toolbar);
            if(primary==null){
                // The first pane attaches to the toolbar's top-right node.
                AddSnapSlot(slots,toolbar,"left","right",ToolbarTopRightAttachmentPoint(t));
            }else if(primary!=this){
                // Keep the exposed top-right node available at the end of the
                // snapped row, so more panes (including detached toolbars) can
                // extend the group instead of being limited to two windows.
                foreach(ForgeWindow pane in SnapGroup(toolbar).Where(peer=>peer!=toolbar&&
                    peer!=this&&!peer.IsDisposed&&peer.Visible&&
                    peer.WindowState==FormWindowState.Normal&&
                    IsTopmostToolbarRowMember(peer,toolbar)))
                    AddSnapSlot(slots,pane,"left","right",
                        ToolbarTopRightAttachmentPoint(pane.Bounds));
                // Every pane of the group (the first row pane, the rest of the
                // row, and panes already snapped underneath) offers EVERY free
                // bottom node it has. The node nearest the dragged window's
                // top-left wins below, so a pane can be stacked under any
                // snapped pane and lands where the user drags it. (Previously
                // one global "farthest-left" slot suppressed all of these.)
                foreach(ForgeWindow parent in SnapGroup(toolbar).Where(peer=>peer!=toolbar&&
                    peer!=this&&!peer.IsDisposed&&peer.Visible&&
                    peer.WindowState==FormWindowState.Normal)){
                    if(!HasRoomForWindowBelow(toolbar,parent,this))continue;
                    int parentWidth;
                    foreach(double parentRatio in AvailableBottomRatios(parent,moving.Size,out parentWidth)){
                        var parentSlot=AddSnapSlot(slots,parent,"top","bottom",new Point(),0.0);
                        parentSlot.OwnRatio=0.0;
                        parentSlot.TargetRatio=parentRatio;
                        parentSlot.BottomWidth=parentWidth;
                    }
                }
            }
            foreach(SnapCandidate slot in slots){
                if(!FitSnapCandidate(slot,moving.Size,toolbar))continue;
                Rectangle proposed=new Rectangle(slot.Position,slot.Size);
                if(proposed.IntersectsWith(t)||
                   proposed.Bottom>Screen.FromControl(toolbar).WorkingArea.Bottom||
                   !ClearOfReceiverGroup(proposed,this,slot.Window))continue;
                // Distance from the dragged window's top-left to the slot's.
                int distance=Math.Abs(slot.Position.X-moving.Left)+Math.Abs(slot.Position.Y-moving.Top);
                if(distance>reach*2)continue;
                slot.Score=distance;
                bool slotBottom=slot.OwnEdge=="top"&&slot.TargetEdge=="bottom";
                bool bestBottom=best!=null&&best.OwnEdge=="top"&&best.TargetEdge=="bottom";
                // A side (row-extension) node the drag is genuinely near
                // always outranks a bottom slot: the farthest-left bottom
                // point must not override snapping to a top-right node.
                if(best==null)best=slot;
                else if(!slotBottom&&bestBottom)best=slot;
                else if(slotBottom==bestBottom&&slot.Score<best.Score)best=slot;
            }
        }
        return best;
    }
    private bool FitSnapCandidate(SnapCandidate slot,Size movingSize,ForgeWindow toolbar)
    {
        ForgeWindow target=slot.Window;
        if(target==null||target.IsDisposed)return false;
        int width=movingSize.Width,height=movingSize.Height;
        if(slot.OwnEdge=="top"&&slot.TargetEdge=="bottom"){
            int availableHeight=Screen.FromControl(target).WorkingArea.Bottom-target.Bottom;
            int slotWidth=slot.BottomWidth>0?slot.BottomWidth:MinimumSize.Width;
            width=slotWidth;height=Math.Min(height,availableHeight);
            // Stacked beside the toolbar: when this window and the one above
            // it together reach the toolbar's height or more, this window is
            // shortened to end exactly at the toolbar's bottom.
            if(toolbar!=null&&!toolbar.IsDisposed&&target!=toolbar&&
               target.Top>=toolbar.Top&&target.Bottom<toolbar.Bottom&&
               target.Height+height>=toolbar.Height){
                int fit=toolbar.Bottom-target.Bottom;
                if(fit>=MinimumSize.Height)height=fit;
            }
            if(width<MinimumSize.Width||height<MinimumSize.Height)return false;
            int belowX=target.Left+(int)Math.Round(target.Width*slot.TargetRatio-width*slot.OwnRatio);
            if(belowX<target.Left||belowX+width>target.Right)return false;
            slot.Position=new Point(belowX,target.Bottom);slot.Size=new Size(width,height);return true;
        }
        Rectangle targetWorkArea=Screen.FromControl(target).WorkingArea;
        height=Math.Min(height,targetWorkArea.Bottom-target.Top);
        if(height<MinimumSize.Height)return false;
        int top=target.Top+(int)Math.Round(target.Height*slot.TargetRatio-height*slot.OwnRatio);
        top=Math.Max(toolbar.Top,Math.Min(top,toolbar.Bottom-height));
        Rectangle usable=Screen.FromControl(target).WorkingArea;
        int xside=slot.OwnEdge=="left"?target.Right:target.Left-movingSize.Width;
        int maxWidth=slot.OwnEdge=="left"?usable.Right-xside:
            target.Left-usable.Left;
        foreach(ForgeWindow peer in SnapGroup(toolbar)){
            if(peer==target||peer==this||peer.IsDisposed||!peer.Visible||peer.Bottom<=top||peer.Top>=top+height)continue;
            if(slot.OwnEdge=="left"&&peer.Left>=target.Right)maxWidth=Math.Min(maxWidth,peer.Left-target.Right);
            if(slot.OwnEdge=="right"&&peer.Right<=target.Left)maxWidth=Math.Min(maxWidth,target.Left-peer.Right);
        }
        width=Math.Min(movingSize.Width,maxWidth);
        if(width<MinimumSize.Width)return false;
        int sideX=slot.OwnEdge=="left"?target.Right:target.Left-width;
        slot.Position=new Point(sideX,top);slot.Size=new Size(width,height);return true;
    }
    private static SnapCandidate AddSnapSlot(List<SnapCandidate> slots,ForgeWindow window,
        string ownEdge,string targetEdge,Point position,double ratio=0)
    {
        var slot=new SnapCandidate();
        slot.Window=window;slot.OwnEdge=ownEdge;slot.TargetEdge=targetEdge;
        slot.OwnRatio=ratio;slot.TargetRatio=ratio;slot.Position=position;
        slot.MinimumWidth=window==null?1:window.MinimumSize.Width;
        slots.Add(slot);return slot;
    }
    private static int MaxSnapHeight(ForgeWindow toolbar,string ownEdge,string targetEdge,int top)
    {
        return toolbar==null?0:Screen.FromControl(toolbar).WorkingArea.Bottom-top;
    }
    private const int BottomNodeSpacing=8;
    private static int BottomSlotStep(int slotWidth)
    {
        if(slotWidth<=0)return NodeGrid;
        return Math.Max(NodeGrid,slotWidth);
    }
    private static int BottomSnapNodeCount(int length,int slotWidth)
    {
        if(length<=0||slotWidth<=0||slotWidth>length)return 0;
        return 1+(length-slotWidth)/BottomSlotStep(slotWidth);
    }
    private static double[] BottomSnapNodeRatios(int length,int slotWidth)
    {
        int count=BottomSnapNodeCount(length,slotWidth);
        var ratios=new double[count];
        int step=BottomSlotStep(slotWidth);
        for(int i=0;i<count;i++)
            ratios[i]=(i*step)/(double)Math.Max(1,length);
        return ratios;
    }
    private static int BottomSnapNodeOffset(int childLeft,int parentLeft)
    {
        return childLeft-parentLeft;
    }
    private static int BottomSnapChildLeft(int parentLeft,int nodeOffset)
    {
        return parentLeft+nodeOffset;
    }
    private static Point ToolbarTopRightAttachmentPoint(Rectangle toolbarBounds)
    {
        return new Point(toolbarBounds.Right,toolbarBounds.Top);
    }
    private static bool IsToolbarTopRightAttachment(ForgeWindow child,ForgeWindow parent)
    {
        return child!=null&&parent!=null&&IsToolbarWindow(parent.LayoutId)&&
            child.attachedTo==parent.LayoutId&&child.ownEdge=="left"&&child.targetEdge=="right";
    }
    private static ForgeWindow PrimaryToolbarPane(ForgeWindow toolbar)
    {
        if(toolbar==null)return null;
        return SnapGroup(toolbar).Where(child=>child!=toolbar&&!child.IsDisposed&&
            child.Visible&&child.WindowState==FormWindowState.Normal&&
            IsTopmostToolbarRowMember(child,toolbar))
            .OrderBy(child=>Math.Abs(child.Top-toolbar.Top))
            .ThenBy(child=>child.Left).FirstOrDefault();
    }
    private static int BottomPaneSlotWidth(int movingWidth,int minimumWidth,int[] existingWidths)
    {
        int width=existingWidths!=null&&existingWidths.Length>0
            ?existingWidths[0]:movingWidth;
        return Math.Max(minimumWidth,width);
    }
    // One global potential snap point for panes joining beneath a snapped
    // top row: the farthest-left free slot along the combined axis of every
    // row window, with any windows already snapped beneath that axis treated
    // as occupied space. The slot attaches to the row pane covering it.
    private bool AddGlobalLeftmostBottomSlot(List<SnapCandidate> slots,
        ForgeWindow toolbar,Size movingSize)
    {
        ForgeWindow[] row=SnapGroup(toolbar).Where(peer=>peer!=toolbar&&peer!=this&&
            !peer.IsDisposed&&peer.Visible&&peer.WindowState==FormWindowState.Normal&&
            IsTopmostToolbarRowMember(peer,toolbar)).ToArray();
        if(row.Length==0)return false;
        ForgeWindow[] occupied=SnapGroup(toolbar).Where(peer=>peer!=this&&
            !peer.IsDisposed&&peer.Visible&&peer.WindowState==FormWindowState.Normal)
            .ToArray();
        ForgeWindow[] templates=occupied.Where(peer=>peer.attachedTo!=null&&
            peer.ownEdge=="top"&&peer.targetEdge=="bottom").OrderBy(peer=>peer.Left)
            .ToArray();
        int width=BottomPaneSlotWidth(
            Math.Min(movingSize.Width,row.Max(peer=>peer.Width)),
            MinimumSize.Width,templates.Select(peer=>peer.Width).ToArray());
        int rowLeft=Math.Min(row.Min(peer=>peer.Left),toolbar.Left);
        int rowRight=Math.Max(row.Max(peer=>peer.Right),toolbar.Right);
        for(int x=rowLeft;x+width<=rowRight;x+=NodeGrid){
            ForgeWindow cover=row.FirstOrDefault(peer=>x>=peer.Left&&x<peer.Right);
            if(cover==null||x+width>cover.Right)continue;
            Rectangle proposed=new Rectangle(x,cover.Bottom,width,
                Math.Max(0,Screen.FromControl(cover).WorkingArea.Bottom-cover.Bottom));
            if(proposed.Height<MinimumSize.Height)continue;
            if(occupied.Any(peer=>proposed.IntersectsWith(peer.Bounds)))continue;
            var slot=AddSnapSlot(slots,cover,"top","bottom",new Point(),0.0);
            slot.OwnRatio=0.0;
            slot.TargetRatio=(x-cover.Left)/(double)Math.Max(1,cover.Width);
            slot.BottomWidth=width;
            slot.GlobalLeftmost=true;
            return true;
        }
        return false;
    }
    private static List<Rectangle> AvailableBottomSlots(Rectangle area,int width,
        Rectangle[] occupied)
    {
        var slots=new List<Rectangle>();
        if(width<=0||area.Height<=0||width>area.Width)return slots;
        Rectangle[] bounds=occupied??new Rectangle[0];
        // Keep each incoming pane's top-left node on Forge's pixel node grid.
        // Scan occupied intervals one pixel at a time, then advance by one
        // pane width after each fit so offset panes do not hide available capacity.
        // Only one node is offered: the farthest-left spot where the pane
        // fits. Panes fill the bottom from the left, one after another.
        int x=area.Left;
        while(x+width<=area.Right){
            Rectangle proposed=new Rectangle(x,area.Top,width,area.Height);
            if(bounds.Any(item=>proposed.IntersectsWith(item))){x+=NodeGrid;continue;}
            slots.Add(proposed);break;
        }
        return slots;
    }
    private static bool TryFindLeftmostBottomSlot(Rectangle area,int width,
        Rectangle[] occupied,out Rectangle slot)
    {
        List<Rectangle> slots=AvailableBottomSlots(area,width,occupied);
        slot=slots.Count==0?Rectangle.Empty:slots[0];
        return slots.Count>0;
    }
    // Every free bottom node under target, as ratios along its width, for a
    // pane of the group's template width (or the incoming width).
    private List<double> AvailableBottomRatios(ForgeWindow target,Size movingSize,out int slotWidth)
    {
        var ratios=new List<double>();slotWidth=0;
        if(target==null)return ratios;
        ForgeWindow[] templates=SnapGroup(target).Where(peer=>peer!=target&&peer!=this&&
            !peer.IsDisposed&&peer.Visible&&peer.WindowState==FormWindowState.Normal&&
            peer.attachedTo==target.LayoutId&&peer.ownEdge=="top"&&peer.targetEdge=="bottom")
            .OrderBy(peer=>peer.Left).ToArray();
        int width=BottomPaneSlotWidth(Math.Min(movingSize.Width,target.Width),
            MinimumSize.Width,templates.Select(peer=>peer.Width).ToArray());
        int height=Math.Min(movingSize.Height,Screen.FromControl(target).WorkingArea.Bottom-target.Bottom);
        if(width>target.Width||height<MinimumSize.Height)return ratios;
        Rectangle[] occupied=SnapGroup(target).Where(peer=>peer!=target&&peer!=this&&
            !peer.IsDisposed&&peer.Visible&&peer.WindowState==FormWindowState.Normal)
            .Select(peer=>peer.Bounds).ToArray();
        Rectangle area=new Rectangle(target.Left,target.Bottom,target.Width,
            Math.Max(0,Screen.FromControl(target).WorkingArea.Bottom-target.Bottom));
        foreach(Rectangle slot in AvailableBottomSlots(area,width,occupied))
            ratios.Add((slot.Left-target.Left)/(double)Math.Max(1,target.Width));
        slotWidth=width;return ratios;
    }
    private bool TryFirstAvailableBottomSlot(ForgeWindow target,ForgeWindow toolbar,
        Size movingSize,out double ratio,out int slotWidth)
    {
        ratio=0.5;slotWidth=0;
        if(target==null||toolbar==null)return false;
        ForgeWindow[] templates=SnapGroup(target).Where(peer=>peer!=target&&peer!=this&&
            !peer.IsDisposed&&peer.Visible&&peer.WindowState==FormWindowState.Normal&&
            peer.attachedTo==target.LayoutId&&peer.ownEdge=="top"&&peer.targetEdge=="bottom")
            .OrderBy(peer=>peer.Left).ToArray();
        int width=BottomPaneSlotWidth(Math.Min(movingSize.Width,target.Width),
            MinimumSize.Width,templates.Select(peer=>peer.Width).ToArray());
        int height=Math.Min(movingSize.Height,Screen.FromControl(target).WorkingArea.Bottom-target.Bottom);
        if(width>target.Width||height<MinimumSize.Height)return false;
        ForgeWindow[] occupied=SnapGroup(target).Where(peer=>peer!=target&&peer!=this&&
            !peer.IsDisposed&&peer.Visible&&peer.WindowState==FormWindowState.Normal).ToArray();
        Rectangle area=new Rectangle(target.Left,target.Bottom,target.Width,
            Math.Max(0,Screen.FromControl(target).WorkingArea.Bottom-target.Bottom));
        Rectangle slot;
        if(!TryFindLeftmostBottomSlot(area,width,
            occupied.Select(peer=>peer.Bounds).ToArray(),out slot))return false;
        ratio=(slot.Left-target.Left)/(double)Math.Max(1,target.Width);
        slotWidth=width;return true;
    }
    private static bool HasRoomForWindowBelow(ForgeWindow toolbar,ForgeWindow parent,ForgeWindow child)
    {
        return toolbar!=null&&parent!=null&&child!=null&&
            Screen.FromControl(parent).WorkingArea.Bottom-parent.Bottom>=child.MinimumSize.Height&&
            parent.Width>=child.MinimumSize.Width;
    }
    private void SnapToPerimeterNode(SnapCandidate match)
    {
        if(match!=null && (match.Window==null || match.Window.IsDisposed || !match.Window.Visible))match=null;
        bool rigidGroupCommit=activeSnapGroupSnapshot!=null&&activeSnapGroupSnapshot.ContainsKey(this);
        Dictionary<ForgeWindow,KeyValuePair<Rectangle,Bitmap>> wipeBefore=null;
        if(match!=null){
            var touched=new List<ForgeWindow>(SnapGroup(this));touched.AddRange(SnapGroup(match.Window));
            // Orange also where the moving windows land: moved there before
            // the wipe's first frame, they showed uncovered for a moment.
            int sdx=match.Position.X-Left,sdy=match.Position.Y-Top;
            var landing=new List<Rectangle>();
            foreach(ForgeWindow m in SnapGroup(this)){
                if(m.IsDisposed||!m.Visible||m.WindowState!=FormWindowState.Normal)continue;
                if(m==this){
                    Size to=match.Size.Width>=MinimumSize.Width&&match.Size.Height>=MinimumSize.Height?match.Size:Size;
                    landing.Add(new Rectangle(match.Position,new Size(Math.Max(to.Width,Width),Math.Max(to.Height,Height))));
                }else landing.Add(new Rectangle(m.Left+sdx,m.Top+sdy,m.Width,m.Height));
            }
            wipeBefore=CaptureForSnapWipe(touched,SnapGroup(this),landing);
            snapFreezeSplit=true;
        }
        if(match!=null){
            MoveActiveSnapGroupTo(this,match.Position);
            // Even when the sidebar itself is being dragged, it remains the
            // anchor. Reverse the link instead of attaching the sidebar to
            // the visually larger editor. The native preview still follows
            // the moving sidebar and attachment happens only on release.
            if(SnapPriorityForGroup(this)>SnapPriorityForGroup(match.Window)){
                ForgeWindow peer=match.Window;
                attachedTo=null;ownEdge=null;targetEdge=null;
                ownNodeRatio=0;targetNodeRatio=0;nodeSteps=0;
                movingAttached=true;
                try{Location=match.Position;}finally{movingAttached=false;}
                peer.attachedTo=LayoutId;
                peer.ownEdge=match.TargetEdge;peer.targetEdge=match.OwnEdge;
                peer.ownNodeRatio=match.TargetRatio;peer.targetNodeRatio=match.OwnRatio;
                peer.toolbarNodeOffset=(int)Math.Round(((peer.ownEdge=="left"||peer.ownEdge=="right")?Height:Width)*match.OwnRatio);
                peer.nodeSteps=StepsFrom((peer.ownEdge=="left"||peer.ownEdge=="right")?peer.Top:peer.Left,
                    (peer.ownEdge=="left"||peer.ownEdge=="right")?Top:Left);
                if(!rigidGroupCommit)FollowConnectedWindows(this);
                InvalidateAllNodeFrames();
                Trace("Sidebar anchor "+LayoutId+"."+match.OwnEdge+" received "+peer.LayoutId+"."+match.TargetEdge);
            }else{
                attachedTo=match.Window.LayoutId;ownEdge=match.OwnEdge;targetEdge=match.TargetEdge;
                ownNodeRatio=match.OwnRatio;targetNodeRatio=match.TargetRatio;
                ForgeWindow snapToolbar=ToolbarForGroup(match.Window);
                toolbarNodeOffset=match.Window==snapToolbar&&snapToolbar!=null&&
                    (ownEdge=="left"||ownEdge=="right")
                    ?(int)Math.Round(snapToolbar.Height*targetNodeRatio)
                    :toolbarNodeOffset;
                bottomNodeOffset=ownEdge=="top"&&targetEdge=="bottom"
                    ?BottomSnapNodeOffset(match.Position.X,match.Window.Left):0;
                nodeSteps=StepsFrom((ownEdge=="left"||ownEdge=="right")?match.Position.Y:match.Position.X,
                    (ownEdge=="left"||ownEdge=="right")?match.Window.Top:match.Window.Left);
                ForgeWindow _tb=ToolbarForGroup(match.Window);
                if(_tb!=null&&!_tb.IsDisposed&&WindowState==FormWindowState.Normal){
                    int maxHeight=MaxSnapHeight(_tb,ownEdge,targetEdge,match.Position.Y);
                    if(Height>maxHeight)Height=maxHeight;
                    if(ownEdge=="top"&&targetEdge=="bottom"&&Width>match.Window.Width)
                        Width=match.Window.Width;
                }
                movingAttached=true;
                try{
                    if(match.Size.Width>=MinimumSize.Width&&match.Size.Height>=MinimumSize.Height)
                        Size=match.Size;
                    Location=match.Position;
                }finally{movingAttached=false;}
                if(!rigidGroupCommit)FollowConnectedWindows(this);
                InvalidateAllNodeFrames();
                Trace("Magnetically attached "+LayoutId+"."+ownEdge+" to "+attachedTo+"."+targetEdge);
            }
        }else{
            attachedTo=null;ownEdge=null;targetEdge=null;
            ownNodeRatio=0;targetNodeRatio=0;toolbarNodeOffset=0;
            SnapToScreenBoundary();InvalidateAllNodeFrames();
        }
        if(!rigidGroupCommit)NormalizeSideBySideGroup(this);
        UpdateWorkshopBar();
        RunSnapWipe(wipeBefore);
    }
    private bool CreatesAnchorCycle(ForgeWindow other)
    {
        var visited=new HashSet<string>();
        while(other!=null&&other.attachedTo!=null&&visited.Add(other.LayoutId)){
            if(other.attachedTo==LayoutId)return true;
            other=FindLayoutWindow(other.attachedTo);
        }
        return false;
    }
    private void SnapToScreenBoundary()
    {
        // Screen edges are not Forge snap targets. Windows itself owns any
        // taskbar/monitor edge snapping through its native window manager.
    }
    // Where FollowRecursively would put attached windows, without moving
    // anything (drag preview): positions only, sizes kept.
    private static void PreviewFollow(ForgeWindow source,Dictionary<ForgeWindow,Rectangle> placed,HashSet<string> visited,ForgeWindow toolbar)
    {
        if(source==null||!visited.Add(source.LayoutId))return;
        Rectangle src=placed.ContainsKey(source)?placed[source]:source.Bounds;
        foreach(ForgeWindow item in AllFloatingWindows()){
            if(item==source||item.attachedTo!=source.LayoutId||item.WindowState!=FormWindowState.Normal||item.IsDisposed||!item.Visible)continue;
            if(placed.ContainsKey(item)&&item!=toolbar){PreviewFollow(item,placed,visited,toolbar);continue;}
            Point point=item.Location;
            bool vertical=item.ownEdge=="left"||item.ownEdge=="right";
            int fixedOffset=vertical&&IsToolbarWindow(source.LayoutId)
                ?item.toolbarNodeOffset
                :(int)Math.Round((vertical?src.Height:src.Width)*item.targetNodeRatio);
            int movingOffset=(int)Math.Round((vertical?item.Height:item.Width)*item.ownNodeRatio);
            if(item.ownEdge=="left"&&item.targetEdge=="right"){
                if(IsToolbarTopRightAttachment(item,source))point=ToolbarTopRightAttachmentPoint(src);
                else{point.X=src.Right+SnapGap;point.Y=src.Top+fixedOffset-movingOffset;}
            }else if(item.ownEdge=="right"&&item.targetEdge=="left"){
                point.X=src.Left-item.Width-SnapGap;point.Y=src.Top+fixedOffset-movingOffset;
            }else if(item.ownEdge=="top"&&item.targetEdge=="bottom"){
                point.Y=src.Bottom+SnapGap;point.X=BottomSnapChildLeft(src.Left,item.bottomNodeOffset);
            }else if(item.ownEdge=="bottom"&&item.targetEdge=="top"){
                point.Y=src.Top-item.Height-SnapGap;point.X=src.Left+fixedOffset-movingOffset;
            }else continue;
            Rectangle tb=placed.ContainsKey(toolbar)?placed[toolbar]:toolbar.Bounds;
            if(IsToolbarWindow(toolbar.LayoutId)&&!IsToolbarWindow(item.LayoutId)&&
               IsHorizontalToolbarMember(item,toolbar)&&item.attachedTo!=toolbar.LayoutId)
                point.Y=Math.Max(tb.Top,Math.Min(point.Y,tb.Bottom-item.Height));
            else if(IsBelowToolbarMember(item,toolbar))point.Y=Math.Max(point.Y,src.Bottom);
            placed[item]=new Rectangle(point,item.Size);
            PreviewFollow(item,placed,visited,toolbar);
        }
    }
    private static void FollowConnectedWindows(ForgeWindow source)
    {
        // A drag always owns the layout; members must not chase each other.
        if(draggingWindow!=null||movingAttached||loadingLayout||movingSnapGroupAsUnit||
           source==null||source.IsDisposed)return;
        movingAttached=true;
        try{
            var visited=new HashSet<string>();
            FollowRecursively(source,visited);
        }finally{movingAttached=false;}
    }
    private static void FollowRecursively(ForgeWindow source,HashSet<string> visited)
    {
        if(!visited.Add(source.LayoutId))return;
        foreach(ForgeWindow item in AllFloatingWindows()){
            if(item==source||item.attachedTo!=source.LayoutId||item.WindowState!=FormWindowState.Normal)continue;
            Point point=item.Location;
            bool vertical=item.ownEdge=="left"||item.ownEdge=="right";
            int fixedOffset=vertical&&IsToolbarWindow(source.LayoutId)
                ?item.toolbarNodeOffset
                :(int)Math.Round((vertical?source.Height:source.Width)*item.targetNodeRatio);
            int movingOffset=(int)Math.Round((vertical?item.Height:item.Width)*item.ownNodeRatio);
            if(item.ownEdge=="left"&&item.targetEdge=="right"){
                if(IsToolbarTopRightAttachment(item,source)){
                    // The first snapped pane owns the toolbar's top-right
                    // node, regardless of old saved ratios or resize history.
                    item.ownNodeRatio=0;item.targetNodeRatio=0;item.toolbarNodeOffset=0;
                    point=ToolbarTopRightAttachmentPoint(source.Bounds);
                }else{
                    point.X=source.Right+SnapGap;point.Y=source.Top+fixedOffset-movingOffset;
                }
            }else if(item.ownEdge=="right"&&item.targetEdge=="left"){
                point.X=source.Left-item.Width-SnapGap;point.Y=source.Top+fixedOffset-movingOffset;
            }else if(item.ownEdge=="top"&&item.targetEdge=="bottom"){
                // Keep the originally selected bottom node fixed relative to
                // the parent's left edge, independent of parent width changes.
                point.Y=source.Bottom+SnapGap;
                point.X=BottomSnapChildLeft(source.Left,item.bottomNodeOffset);
            }else if(item.ownEdge=="bottom"&&item.targetEdge=="top"){
                point.Y=source.Top-item.Height-SnapGap;point.X=source.Left+fixedOffset-movingOffset;
            }
            // Resize/move of the receiver must not push an attached, smaller
            // child beyond the receiver's perpendicular window frame.
            ForgeWindow toolbar=SidebarGroupRoot(source);
            if(toolbar!=null&&IsToolbarWindow(toolbar.LayoutId)&&!IsToolbarWindow(item.LayoutId)&&
               IsHorizontalToolbarMember(item,toolbar)&&item.attachedTo!=toolbar.LayoutId){
                point.Y=Math.Max(toolbar.Top,Math.Min(point.Y,toolbar.Bottom-item.Height));
            }else if(toolbar!=null&&IsToolbarWindow(toolbar.LayoutId)&&
                     IsBelowToolbarMember(item,toolbar)){
                point.Y=Math.Max(point.Y,source.Bottom);
                int remainingHeight=Screen.FromControl(item).WorkingArea.Bottom-point.Y;
                if(item.Height>remainingHeight&&remainingHeight>=item.MinimumSize.Height)
                    item.Height=remainingHeight;
                int groupWidth=MaxGroupWindowWidth(source);
                if(item.Width>groupWidth&&groupWidth>=item.MinimumSize.Width)
                    item.Width=groupWidth;
                // A below-member may span across beneath the whole top row,
                // so keep it inside the group's combined extent, not just the
                // window it is attached to.
                int rowLeft=source.Left,rowRight=source.Right;
                foreach(ForgeWindow member in SnapGroup(toolbar)){
                    if(member==null||member.IsDisposed)continue;
                    rowLeft=Math.Min(rowLeft,member.Left);
                    rowRight=Math.Max(rowRight,member.Right);
                }
                point.X=Math.Max(rowLeft,Math.Min(point.X,rowRight-item.Width));
            }else if(vertical && item.Height<=source.Height)
                point.Y=Math.Max(source.Top,Math.Min(point.Y,source.Bottom-item.Height));
            if(!vertical&&item.Width<=source.Width&&!IsToolbarTopRightAttachment(item,source))
                point.X=Math.Max(source.Left,Math.Min(point.X,source.Right-item.Width));
            item.Location=point;
            FollowRecursively(item,visited);
        }
    }
    private static void ReadWindowLayout()
    {
        if(lastLayout.Count>0)return;
        ReadLayoutFile(LayoutPath,NodeGrid);
        if(lastLayout.Count>0)return;
        ReadLayoutFile(LegacyLayoutPath,LegacyNodeGrid);
    }
    private static void ReadLayoutFile(string path,int stepScale)
    {
        if(!File.Exists(path))return;
        try{
            foreach(string line in File.ReadAllLines(path)){
                string[] fields=line.Split('\t');
                if(fields.Length<10||!Regex.IsMatch(fields[0],@"^(main|sidebar-[a-z0-9-]+|(?:tool|section)-[a-z0-9_-]+)$"))continue;
                if(stepScale!=NodeGrid){
                    int steps;
                    if(int.TryParse(fields[9],NumberStyles.Integer,CultureInfo.InvariantCulture,out steps))
                        fields[9]=(steps*stepScale).ToString(CultureInfo.InvariantCulture);
                }
                lastLayout[fields[0]]=fields;
            }
        }catch(Exception e){Trace("Saved layout could not load: "+e.Message);}
    }
    private static Rectangle OnScreen(Rectangle rect)
    {
        if(rect.Width<260||rect.Height<200)return Rectangle.Empty;
        Rectangle area=Screen.PrimaryScreen.WorkingArea;
        foreach(Screen screen in Screen.AllScreens){
            if(Rectangle.Intersect(screen.WorkingArea,rect).Width>=90 &&
               Rectangle.Intersect(screen.WorkingArea,rect).Height>=50){
                area=screen.WorkingArea;break;
            }
        }
        // Screens can be unplugged between launches. Restore fully inside
        // a connected work area rather than reviving off-screen dialogs.
        int width=Math.Min(rect.Width,area.Width),height=Math.Min(rect.Height,area.Height);
        int x=Math.Max(area.Left,Math.Min(rect.X,area.Right-width));
        int y=Math.Max(area.Top,Math.Min(rect.Y,area.Bottom-height));
        return new Rectangle(x,y,width,height);
    }
    private static void RestoreWindowLocation(ForgeWindow window)
    {
        ReadWindowLayout();
        string[] values;
        if(!lastLayout.TryGetValue(window.LayoutId,out values))return;
        try{
            int x=int.Parse(values[1],CultureInfo.InvariantCulture),y=int.Parse(values[2],CultureInfo.InvariantCulture);
            int w=int.Parse(values[3],CultureInfo.InvariantCulture),h=int.Parse(values[4],CultureInfo.InvariantCulture);
            Rectangle bounds=OnScreen(new Rectangle(x,y,w,h));
            if(bounds==Rectangle.Empty)return;
            loadingLayout=true;
            try {
                window.StartPosition=FormStartPosition.Manual;window.Bounds=bounds;
                if(values[5]=="max")window.WindowState=FormWindowState.Maximized;
                window.attachedTo=values[6]=="-"?null:values[6];
                window.ownEdge=values[7]=="-"?null:values[7];
                window.targetEdge=values[8]=="-"?null:values[8];
                window.nodeSteps=int.Parse(values[9],CultureInfo.InvariantCulture);
                if(values.Length>=12){
                    window.ownNodeRatio=double.Parse(values[10],CultureInfo.InvariantCulture);
                    window.targetNodeRatio=double.Parse(values[11],CultureInfo.InvariantCulture);
                }else{
                    window.ownNodeRatio=0;
                    ForgeWindow parentWindow=FindLayoutWindow(window.attachedTo);
                    int parentLength=parentWindow==null?1:((window.ownEdge=="left"||window.ownEdge=="right")?parentWindow.Height:parentWindow.Width);
                    window.targetNodeRatio=(window.nodeSteps*NodeGrid)/(double)Math.Max(1,parentLength);
                }
                ForgeWindow savedParent=FindLayoutWindow(window.attachedTo);
                window.bottomNodeOffset=window.ownEdge=="top"&&window.targetEdge=="bottom"
                    ?(values.Length>=13?int.Parse(values[12],CultureInfo.InvariantCulture):
                      savedParent!=null?BottomSnapNodeOffset(window.Left,savedParent.Left):window.nodeSteps*NodeGrid)
                    :0;
                int savedParentLength=savedParent==null?1:
                    ((window.ownEdge=="left"||window.ownEdge=="right")?savedParent.Height:savedParent.Width);
                window.toolbarNodeOffset=values.Length>=14
                    ?int.Parse(values[13],CultureInfo.InvariantCulture)
                    :(int)Math.Round(savedParentLength*window.targetNodeRatio);
            }finally{loadingLayout=false;}
            ForgeWindow parent=FindLayoutWindow(window.attachedTo);
            if(parent!=null)FollowConnectedWindows(parent);
        }catch(Exception e){Trace("Skipping invalid window layout: "+e.Message);}
    }
    private static void PersistWindowLayout()
    {
        if(loadingLayout)return;
        try{
            ReadWindowLayout();
            foreach(ForgeWindow window in AllFloatingWindows()){
                Rectangle rect=window.WindowState==FormWindowState.Normal?window.Bounds:window.RestoreBounds;
                if(rect.Width<260||rect.Height<200)continue;
                string[] values=new string[]{window.LayoutId,rect.X.ToString(CultureInfo.InvariantCulture),
                    rect.Y.ToString(CultureInfo.InvariantCulture),rect.Width.ToString(CultureInfo.InvariantCulture),
                    rect.Height.ToString(CultureInfo.InvariantCulture),window.WindowState==FormWindowState.Maximized?"max":"normal",
                    window.attachedTo??"-",window.ownEdge??"-",window.targetEdge??"-",
                    window.nodeSteps.ToString(CultureInfo.InvariantCulture),
                    window.ownNodeRatio.ToString("R",CultureInfo.InvariantCulture),
                    window.targetNodeRatio.ToString("R",CultureInfo.InvariantCulture),
                    window.bottomNodeOffset.ToString(CultureInfo.InvariantCulture),
                    window.toolbarNodeOffset.ToString(CultureInfo.InvariantCulture)};
                lastLayout[window.LayoutId]=values;
            }
            Directory.CreateDirectory(Path.GetDirectoryName(LayoutPath));
            var lines=new List<string>();
            foreach(var pair in lastLayout)lines.Add(String.Join("\t",pair.Value));
            File.WriteAllLines(LayoutPath,lines.ToArray());
        }catch(Exception e){Trace("Could not save layout: "+e.Message);}
    }
    protected override void OnActivated(EventArgs e)
    {
        base.OnActivated(e);
        bool snapGroupMember=IsToolbarWindow(LayoutId)||IsSnappedWindow(this);
        bool restoringGroup=HasMinimizedSnapGroupMember(this);
        if(IsHandleCreated&&WindowState==FormWindowState.Normal&&
           (previousWindowState==FormWindowState.Minimized||restoringGroup))
            QueueTaskbarSnapGroupRestore();
        if(mainWindow==null||IsDisposed)return;
        // A taskbar click activates an already-normal toolbar without a
        // minimize/restore transition. The pointer is outside Forge windows,
        // so queue a group raise after Windows finishes its activation/z-order
        // work. Ignore hover-only activation over another Forge window.
        if(snapGroupMember&&Control.MouseButtons==MouseButtons.None&&
           WindowState==FormWindowState.Normal&&!restoringGroup&&
           !IsCursorOverForgeWindow())QueueTaskbarSnapGroupRestore();
        else if(snapGroupMember&&Control.MouseButtons!=MouseButtons.None)
            DeferSnapGroupRaise();
        BeginInvoke(new Action(delegate{if(!IsDisposed)UpdateWorkshopBar();}));
    }
    private void DeferSnapGroupRaise()
    {
        if(IsDisposed||!IsHandleCreated)return;
        BeginInvoke(new Action(delegate{
            if(IsDisposed||!IsHandleCreated)return;
            var timer=new Timer();timer.Interval=50;
            timer.Tick+=delegate{
                // Activation can occur on mouse-down; raising before mouse-up
                // may cancel WinForms' Click event. Keep waiting through slow
                // clicks and drags, then raise only after input is released.
                if(Control.MouseButtons!=MouseButtons.None)return;
                timer.Stop();timer.Dispose();
                // The click may have unsnapped this window; never restore
                // stale group order after it has become independent.
                if(!IsDisposed&&Visible&&ContainsFocus&&
                   (IsToolbarWindow(LayoutId)||IsSnappedWindow(this)))
                    BringSnapGroupToFront(this);
            };
            timer.Start();
        }));
    }
    private static bool HasMinimizedSnapGroupMember(ForgeWindow seed)
    {
        if(seed==null||(!IsToolbarWindow(seed.LayoutId)&&!IsSnappedWindow(seed)))return false;
        return SnapGroup(seed).Any(member=>member!=null&&!member.IsDisposed&&member.Visible&&
            member.WindowState==FormWindowState.Minimized);
    }
    private static bool IsCursorOverForgeWindow()
    {
        Point cursor=Cursor.Position;
        foreach(ForgeWindow window in AllForgeWindows())
            if(window!=null&&!window.IsDisposed&&window.TopLevel&&window.Visible&&
               window.Opacity>0&&window.WindowState!=FormWindowState.Minimized&&
               window.Bounds.Contains(cursor))return true;
        return false;
    }
    private void QueueTaskbarSnapGroupRestore()
    {
        if(snapGroupRestoreQueued||IsDisposed||!IsHandleCreated)return;
        if(!IsToolbarWindow(LayoutId)&&!IsSnappedWindow(this))return;
        snapGroupRestoreQueued=true;
        BeginInvoke(new Action(delegate{
            if(IsDisposed){snapGroupRestoreQueued=false;return;}
            var timer=new Timer();timer.Interval=50;
            int attempts=0;
            timer.Tick+=delegate{
                if(IsDisposed||!Visible){
                    timer.Stop();timer.Dispose();snapGroupRestoreQueued=false;return;
                }
                // Taskbar activation messages can arrive before WinForms has
                // applied WM_SIZE/SC_RESTORE. Wait briefly for the actual
                // restored state instead of dropping the only group raise.
                if(WindowState==FormWindowState.Normal){
                    timer.Stop();timer.Dispose();snapGroupRestoreQueued=false;
                    if(IsToolbarWindow(LayoutId)||IsSnappedWindow(this))
                        BringSnapGroupToFront(this);
                    return;
                }
                if(++attempts>=20){timer.Stop();timer.Dispose();snapGroupRestoreQueued=false;}
            };
            timer.Start();
        }));
    }
    // Grouped windows and toolbars share one z layer while snapped together.
    // Any z-order change reaching a single member (click, taskbar, program-
    // matic raise) re-bands the whole snap group, so updating one updates all.
    private static bool snapGroupZBandQueued;
    private void QueueSnapGroupZBand()
    {
        if(snapGroupZBandQueued||IsDisposed||!IsHandleCreated)return;
        if(!IsToolbarWindow(LayoutId)&&!IsSnappedWindow(this))return;
        snapGroupZBandQueued=true;
        BeginInvoke(new Action(delegate{
            if(IsDisposed){snapGroupZBandQueued=false;return;}
            var timer=new Timer();timer.Interval=50;
            timer.Tick+=delegate{
                // Raising during an active click can cancel the click's UI
                // handlers; wait for input to be released before re-banding.
                if(Control.MouseButtons!=MouseButtons.None)return;
                timer.Stop();timer.Dispose();snapGroupZBandQueued=false;
                if(IsDisposed||!Visible)return;
                if(IsToolbarWindow(LayoutId)||IsSnappedWindow(this))BringSnapGroupToFront(this);
            };
            timer.Start();
        }));
    }
    private static bool raisingSnapGroup;
    [DllImport("user32.dll",EntryPoint="IsIconic")] private static extern bool IsIconicWindow(IntPtr hwnd);
    [DllImport("user32.dll")] private static extern IntPtr GetWindow(IntPtr hwnd,uint cmd);
    [DllImport("user32.dll")] private static extern bool IsWindowVisible(IntPtr hwnd);
    // The active window, then every other member, with no other visible
    // window between them.
    private static bool SnapGroupStacked(ForgeWindow active,List<ForgeWindow> members)
    {
        if(active==null||!active.IsHandleCreated)return false;
        var left=new HashSet<IntPtr>(members.Select(m=>m.Handle));
        IntPtr h=active.Handle;
        for(int guard=0;left.Count>0&&guard<4096;guard++){
            h=GetWindow(h,2); // GW_HWNDNEXT
            if(h==IntPtr.Zero)return false;
            if(left.Remove(h))continue;
            if(IsWindowVisible(h))return false;
        }
        return left.Count==0;
    }
    private static void BringSnapGroupToFront(ForgeWindow active)
    {
        if(raisingSnapGroup||active==null||active.IsDisposed||!active.Visible||
           active.WindowState==FormWindowState.Minimized)return;
        HashSet<ForgeWindow> group=SnapGroup(active);
        if(group.Count<2)return;
        raisingSnapGroup=true;
        try{
            // A toolbar/window taskbar button may restore only the active Form.
            // Restore its visible peers before rebuilding their shared z-order.
            foreach(ForgeWindow member in group)
                if(member!=null&&!member.IsDisposed&&member.Visible&&
                   member.WindowState==FormWindowState.Minimized)
                    member.WindowState=FormWindowState.Normal;
            var members=group.Where(member=>member!=null&&member!=active&&!member.IsDisposed&&member.Visible&&
                member.IsHandleCreated&&member.WindowState!=FormWindowState.Minimized).ToList();
            // Already stacked together under the active window: nothing to
            // do. Re-stacking anyway set off another z-order change, which
            // queued the next re-stack: after a restore or snap the group
            // re-stacked forever and each pass re-activated its windows, so
            // focus outlines (title buttons, page buttons) blinked on and off.
            if(SnapGroupStacked(active,members))return;
            // Without activating: only the stacking changes, never the focus.
            const uint flags=SWP_NOMOVE|SWP_NOSIZE|SWP_NOACTIVATE|0x0200; // SWP_NOOWNERZORDER
            SetWindowPos(active.Handle,IntPtr.Zero,0,0,0,0,flags); // HWND_TOP
            IntPtr after=active.Handle;
            foreach(ForgeWindow member in members){
                SetWindowPos(member.Handle,after,0,0,0,0,flags);after=member.Handle;
            }
        }finally{raisingSnapGroup=false;}
    }
    // Selecting a toolbar must raise its complete snap group, including when
    // the toolbar was already open. RestoreAndRaiseToolbarGroup raises the
    // snapped windows first and leaves the toolbar itself on top of them.
    private static void RaiseToolbarGroup(ForgeWindow activated)
    {
        if(raisingSnapGroup||activated==null||activated.IsDisposed||
           !IsToolbarWindow(activated.LayoutId)||!activated.Visible||
           activated.WindowState==FormWindowState.Minimized)return;
        RestoreAndRaiseToolbarGroup(activated,false);
    }
    private static void RestoreAndRaiseToolbarGroup(ForgeWindow toolbar,bool activateToolbar)
    {
        if(raisingSnapGroup||toolbar==null||toolbar.IsDisposed||
           !IsToolbarWindow(toolbar.LayoutId))return;
        HashSet<ForgeWindow> group=SnapGroup(toolbar);
        raisingSnapGroup=true;
        try{
            foreach(ForgeWindow member in group)
                if(member!=null&&!member.IsDisposed&&member.Visible&&
                   member.WindowState==FormWindowState.Minimized)
                    member.WindowState=FormWindowState.Normal;
            foreach(ForgeWindow member in group)
                if(member!=null&&member!=toolbar&&!member.IsDisposed&&member.Visible)
                    member.BringToFront();
            if(toolbar.Visible){
                toolbar.BringToFront();
                if(activateToolbar)toolbar.Activate();
            }
        }finally{raisingSnapGroup=false;}
    }
    private static void StartHoverTracking()
    {
        // Windows owns focus and stacking. Refresh title colours when the
        // foreground window changes, without moving or activating windows.
        if(mainWindow==null||hoverTimer!=null)return;
        hoverTimer=new Timer();hoverTimer.Interval=250;
        hoverTimer.Tick+=delegate{
            // While any window is being resized (drag, release animation,
            // reveal) the title colours stay as they are: focus can bounce
            // briefly during the gesture, and flipping the title bar between
            // its inactive and active colours read as a flash at the end.
            foreach(ForgeWindow window in AllForgeWindows())
                if(!window.IsDisposed&&window.ResizeInProgress)return;
            IntPtr foreground=GetForegroundWindow();
            string activeKey="";
            bool found=false;
            foreach(ForgeWindow window in AllForgeWindows()){
                if(window.IsDisposed||!window.IsHandleCreated)continue;
                if(foreground==window.Handle||IsChild(window.Handle,foreground)){activeKey=window.LayoutId;found=true;break;}
            }
            // One of Forge's own helper windows (resize cover, snap ghost) is
            // never a reason to change which title is highlighted.
            if(!found&&foreground!=IntPtr.Zero){
                uint owner;GetWindowThreadProcessId(foreground,out owner);
                if(owner==(uint)Process.GetCurrentProcess().Id)return;
            }
            if(activeKey==hoveredKey)return;
            hoveredKey=activeKey;UpdateWorkshopBar();
        };hoverTimer.Start();
    }
    private static void HighlightWorkshop(string key)
    {
        hoveredKey=key;UpdateWorkshopBar();
    }
    private static void UpdateWorkshopBar()
    {
        // There is no longer a separate WinForms workshop bar.  The detached
        // Tools window owns the workshop registry, and each native Form owns
        // exactly one Forge title bar. Keep hover/selection updates intact.
        UpdateWindowFrameInsets();
        UpdateSnappedChrome();
        UpdateTitleHighlight();
        PublishToolbarRegistry();
    }
    // The orange frame bar belongs to every window and toolbar on all four
    // sides, snapped or not. Attached edges (including the toolbar's row side)
    // keep their band, so the bar never disappears from a shared edge and the
    // content spacing is identical snapped and unsnapped.
    private static void UpdateWindowFrameInsets()
    {
        var frame=new System.Windows.Forms.Padding(FloatingWindowInset);
        foreach(ForgeWindow window in AllFloatingWindows()){
            if(window.IsDisposed||!window.TopLevel||window.Padding==frame)continue;
            window.SuspendLayout();window.Padding=frame;window.ResumeLayout(true);
        }
    }
    private static void UpdateSnappedChrome()
    {
        foreach(ForgeWindow window in AllForgeWindows())
            if(!window.IsDisposed&&window.TopLevel)window.LayoutForgeResizeGrips();
        foreach(ForgeWindow window in AllForgeWindows()){
            bool toolbar=IsToolbarWindow(window.LayoutId);
            bool snapped=IsSnappedWindow(window);
            bool hideClose=snapped&&!toolbar;
            bool hideMinimize=snapped&&!toolbar;
            bool hideMaximize=snapped||toolbar;
            if(window.forgeTitleBar!=null&&!window.forgeTitleBar.IsDisposed)window.forgeTitleBar.SuspendLayout();
            if(window.forgeCloseButton!=null){window.forgeCloseButton.Visible=!hideClose;window.forgeCloseButton.Enabled=!hideClose;}
            if(window.forgeMaximizeButton!=null){window.forgeMaximizeButton.Visible=!hideMaximize;window.forgeMaximizeButton.Enabled=!hideMaximize;}
            if(window.forgeMinimizeButton!=null){window.forgeMinimizeButton.Visible=!hideMinimize;window.forgeMinimizeButton.Enabled=!hideMinimize;}
            if(window.forgeFloatButton!=null){window.forgeFloatButton.Visible=snapped&&!toolbar;window.forgeFloatButton.Enabled=snapped&&!toolbar;}
            // A snapped pane's attached-edge band is not a resize affordance:
            // give it the normal cursor so the shared edge does not invite a
            // drag that would never engage. Every far outside bar keeps its
            // sizing cursor, and toolbars and floating windows keep all of
            // theirs.
            int attachedEdge=AttachedSizingEdge(window);
            bool allEdgesResizable=toolbar||String.IsNullOrEmpty(window.attachedTo);
            // The first second-row pane shows a normal cursor on its leftmost
            // bar: that edge is the row's boundary and never resizes it.
            bool leftBarInert=IsLeftmostSecondRowMember(window);
            foreach(Panel grip in window.forgeResizeGrips){
                if(grip==null||grip.IsDisposed)continue;
                bool gripEnabled=(allEdgesResizable||attachedEdge==0||((int)grip.Tag!=attachedEdge))&&
                    !(leftBarInert&&(int)grip.Tag==WMSZ_LEFT);
                Cursor wanted=gripEnabled?CursorForResizeEdge((int)grip.Tag):Cursors.Default;
                if(grip.Cursor!=wanted)grip.Cursor=wanted;
            }
            if(window.forgeTitleBar!=null&&!window.forgeTitleBar.IsDisposed){
                window.forgeTitleBar.ResumeLayout(true);
                window.LayoutForgeChromeButtons();
            }
            // ShowInTaskbar may recreate a Form handle. Change it only after
            // the native header has its final snapped/floating button layout.
            if(window!=mainWindow){
                bool taskbarVisible=window.TopLevel&&(toolbar||!snapped);
                if(window.ShowInTaskbar!=taskbarVisible)window.ShowInTaskbar=taskbarVisible;
            }
        }
    }
    private static void UpdateTitleHighlight()
    {
        ForgeWindow active=FindLayoutWindow(hoveredKey);
        foreach(ForgeWindow window in AllForgeWindows()){
            if(window.forgeTitleBar==null||window.forgeTitleBar.IsDisposed)continue;
            bool activeWindow=active==window;
            window.forgeTitleBar.BackColor=activeWindow?Color.FromArgb(44,52,76):Color.FromArgb(29,35,51);
            if(window.forgeTitleLabel!=null)window.forgeTitleLabel.ForeColor=activeWindow?Color.FromArgb(246,220,169):Color.FromArgb(213,221,240);
        }
    }
    private static void PublishToolbarRegistry()
    {
        var keys=new List<string>();
        foreach(ForgeWindow window in AllForgeWindows())if(window.Visible)keys.Add(window.LayoutId);
        string joined=String.Join("|",keys.ToArray());
        ForgeWindow hovered=FindLayoutWindow(hoveredKey);
        ForgeWindow hoverOwner=hovered==null?null:ToolbarForGroup(hovered);
        if(hoverOwner==null)hoverOwner=FindLayoutWindow("sidebar-main");
        foreach(ForgeWindow sidebar in AllForgeWindows()){
            if(!IsToolbarWindow(sidebar.LayoutId)||!sidebar.initialized||sidebar.view.CoreWebView2==null)continue;
            // A workshop is duplicated in the global and category toolbar trees.
            // Only its owning snap-group toolbar should receive the hover key.
            string hover=sidebar==hoverOwner&&Regex.IsMatch(hoveredKey,@"^[a-z0-9_-]*$")?hoveredKey:"";
            try{sidebar.view.CoreWebView2.ExecuteScriptAsync("window.forgeWindowRegistry && window.forgeWindowRegistry('"+joined+"','"+hover+"')");}
            catch(Exception error){Trace("Sidebar registry unavailable for "+sidebar.LayoutId+": "+error.Message);}
        }
    }
    private static void OpenExternalInDefaultBrowser(string uri)
    {
        try {
            Uri target;
            if(!Uri.TryCreate(uri,UriKind.Absolute,out target))return;
            if(target.Scheme!="https"&&target.Scheme!="http")return;
            var start=new ProcessStartInfo(target.AbsoluteUri);
            start.UseShellExecute=true;
            Process.Start(start);
        } catch(Exception error){Trace("Default-browser link unavailable: "+error.Message);}
    }
    private void InitializeForgeTitleBar()
    {
        forgeTitleBar=new Panel();forgeTitleBar.Height=38;forgeTitleBar.Dock=DockStyle.Top;
        forgeTitleBar.BackColor=Color.FromArgb(29,35,51);
        forgeTitleLabel=new Label();forgeTitleLabel.Dock=DockStyle.None;
        forgeTitleLabel.Anchor=AnchorStyles.Top|AnchorStyles.Bottom|AnchorStyles.Left|AnchorStyles.Right;
        forgeTitleLabel.AutoEllipsis=true;forgeTitleLabel.TextAlign=ContentAlignment.MiddleLeft;
        forgeTitleLabel.Font=new Font("Segoe UI",10,FontStyle.Bold);
        forgeTitleLabel.ForeColor=Color.FromArgb(213,221,240);
        forgeTitleLabel.Padding=new System.Windows.Forms.Padding(12,0,0,0);
        forgeTitleLabel.Text=Text.Replace("Freedom Forge — ","");
        TextChanged+=delegate{if(forgeTitleLabel!=null)forgeTitleLabel.Text=Text.Replace("Freedom Forge — ","");};
        // The press itself starts a drag and captures the mouse, so WinForms
        // never raises DoubleClick. Read the click count on the press instead.
        forgeTitleLabel.MouseDown+=TitleMouseDown;
        forgeTitleLabel.MouseMove+=delegate{MoveForgeDrag();};
        forgeTitleLabel.MouseUp+=delegate{FinishForgeDrag();};
        forgeTitleBar.MouseDown+=TitleMouseDown;
        forgeTitleBar.MouseMove+=delegate{MoveForgeDrag();};
        forgeTitleBar.MouseUp+=delegate{FinishForgeDrag();};
        // Capturing mouse input to the Form covers dragging outside the title.
        MouseMove+=delegate{MoveForgeDrag();};
        MouseUp+=delegate{FinishForgeDrag();};
        bool toolbarChrome=IsToolbarWindow(LayoutId);
        // Toolbars: orange close, lavender minimize (the UI's own colours).
        var close=CreateChromeButton("×",Color.FromArgb(255,159,86));
        forgeCloseButton=close;
        close.AccessibleName=workshopKey=="sidebar-main"
            ? "Exit Forge and close all windows" : "Close this Forge window";
        close.Click+=delegate{if(IsToolbarWindow(LayoutId)||!IsSnappedWindow(this))Close();};
        var maximize=CreateChromeButton("□",Color.FromArgb(182,161,255));
        forgeMaximizeButton=maximize;
        maximize.Click+=delegate{if(!IsToolbarWindow(LayoutId)&&!IsSnappedWindow(this))ToggleForgeMaximize();};
        var minimize=CreateChromeButton("−",Color.FromArgb(182,161,255));
        forgeMinimizeButton=minimize;
        minimize.Click+=delegate{
            if(IsToolbarWindow(LayoutId))MinimizeSnapGroup(this);
            else if(!IsSnappedWindow(this)){AnimateMinimize(new ForgeWindow[]{this});WindowState=FormWindowState.Minimized;}
        };
        forgeFloatButton=CreateChromeButton("Unsnap",Color.FromArgb(213,221,240));
        forgeFloatButton.Width=64;forgeFloatButton.Font=new Font("Segoe UI",9,FontStyle.Regular);
        forgeFloatButton.AccessibleName="Unsnap this window from its group";
        forgeFloatButton.Click+=delegate{UnsnapWindow(this);};
        forgeTitleBar.Controls.Add(forgeTitleLabel);
        forgeTitleBar.Controls.Add(close);forgeTitleBar.Controls.Add(maximize);forgeTitleBar.Controls.Add(minimize);
        forgeTitleBar.Controls.Add(forgeFloatButton);forgeFloatButton.BringToFront();
        close.BringToFront();maximize.BringToFront();minimize.BringToFront();
        Controls.Add(forgeTitleBar);forgeTitleBar.BringToFront();
        // Dock the header before the fill host, and confine the loading shield
        // to the content host. An editor can never paint underneath its header.
        Controls.SetChildIndex(forgeTitleBar,0);
        forgeTitleBar.ClientSizeChanged+=delegate{LayoutForgeChromeButtons();};
        LayoutForgeChromeButtons();
    }
    private void LayoutForgeChromeButtons()
    {
        if(forgeTitleBar==null||forgeTitleBar.IsDisposed)return;
        int right=forgeTitleBar.ClientSize.Width;
        // Fixed right-to-left placement guarantees the visible order is always
        // Minimize, Maximize, Close, independent of snap-state/z-order changes.
        Button[] buttons=new Button[]{forgeCloseButton,forgeMaximizeButton,forgeMinimizeButton,forgeFloatButton};
        foreach(Button button in buttons){
            if(button==null||button.IsDisposed||!button.Visible)continue;
            right-=button.Width;
            button.SetBounds(right,0,button.Width,forgeTitleBar.ClientSize.Height);
        }
        if(forgeTitleLabel!=null&&!forgeTitleLabel.IsDisposed)
            forgeTitleLabel.SetBounds(0,0,Math.Max(0,right),forgeTitleBar.ClientSize.Height);
    }
    private Button CreateChromeButton(string name,Color color)
    {
        var button=new Button();button.Text=name;button.Dock=DockStyle.None;
        button.Anchor=AnchorStyles.Top|AnchorStyles.Right;
        button.Width=43;button.FlatStyle=FlatStyle.Flat;button.FlatAppearance.BorderSize=0;
        button.BackColor=Color.FromArgb(29,35,51);button.ForeColor=color;
        button.Font=new Font("Segoe UI",12,FontStyle.Regular);
        button.FlatAppearance.MouseOverBackColor=Color.FromArgb(57,67,96);
        button.TabStop=false;
        return button;
    }
    private void TitleMouseDown(object sender,MouseEventArgs e)
    {
        if(e.Button!=MouseButtons.Left)return;
        if(e.Clicks>=2){FinishForgeDrag();ToggleForgeMaximize();return;}
        BeginForgeDrag();
    }
    private Rectangle preMaximizeBounds=Rectangle.Empty;
    private void ToggleForgeMaximize()
    {
        if(!TopLevel||IsSnappedWindow(this)||IsToolbarWindow(LayoutId))return;
        // Plain: no orange cover, the window just takes its new size.
        bool unmaximizing=WindowState==FormWindowState.Maximized;
        if(!unmaximizing)preMaximizeBounds=Bounds;
        Rectangle back=preMaximizeBounds.IsEmpty?RestoreBounds:preMaximizeBounds;
        if(unmaximizing){
            WindowState=FormWindowState.Normal;
            // Exactly the size it had: Windows' own restore size came back a
            // frame width bigger each time.
            if(!back.IsEmpty&&Bounds!=back)SetBounds(back.X,back.Y,back.Width,back.Height,BoundsSpecified.All);
        }
        else WindowState=FormWindowState.Maximized;
    }
    private static void MoveSnapGroupBatch(Dictionary<ForgeWindow,Rectangle> originalBounds,Point delta)
    {
        MoveSnapGroupBatch(originalBounds,delta,null,false);
    }
    // One frozen layout drives the whole group. SWP_NOREDRAW keeps fast drags
    // from repainting every member independently (which reads as drift); the
    // group is refreshed once when the drag ends.
    private static void MoveSnapGroupBatch(Dictionary<ForgeWindow,Rectangle> originalBounds,Point delta,
        ForgeWindow skip,bool noRedrawOthers)
    {
        if(originalBounds==null||originalBounds.Count==0)return;
        var windows=originalBounds.Where(entry=>entry.Key!=null&&!entry.Key.IsDisposed&&
            entry.Key.IsHandleCreated&&entry.Key!=skip).ToArray();
        if(windows.Length==0)return;
        uint flags=SWP_NOZORDER|SWP_NOACTIVATE;
        IntPtr batch=BeginDeferWindowPos(windows.Length);
        bool queued=batch!=IntPtr.Zero;
        if(queued){
            foreach(var entry in windows){
                Rectangle bounds=entry.Value;
                uint entryFlags=flags|(noRedrawOthers&&entry.Key!=skip?SWP_NOREDRAW:0);
                IntPtr next=DeferWindowPos(batch,entry.Key.Handle,IntPtr.Zero,
                    bounds.X+delta.X,bounds.Y+delta.Y,bounds.Width,bounds.Height,entryFlags);
                if(next==IntPtr.Zero){queued=false;break;}
                batch=next;
            }
            if(queued&&EndDeferWindowPos(batch))return;
        }
        // Fallback: still use the captured layout, never live offsets.
        foreach(var entry in windows){
            Rectangle bounds=entry.Value;
            entry.Key.Bounds=new Rectangle(bounds.X+delta.X,bounds.Y+delta.Y,bounds.Width,bounds.Height);
        }
    }
    private static bool MoveActiveSnapGroupTo(ForgeWindow root,Point location)
    {
        Rectangle original;
        if(root==null||activeSnapGroupSnapshot==null||
           !activeSnapGroupSnapshot.TryGetValue(root,out original))return false;
        Point delta=new Point(location.X-original.X,location.Y-original.Y);
        movingAttached=true;
        try{MoveSnapGroupBatch(activeSnapGroupSnapshot,delta);}
        finally{movingAttached=false;}
        return true;
    }
    private void BeginForgeDrag()
    {
        if(!TopLevel||manualWindowDrag)return;
        RaiseToolbarGroup(this);
        ForgeWindow anchor=SnapGroupAnchor(this);
        if(anchor==null||anchor.IsDisposed)anchor=this;
        // A maximized window stays maximized until the press actually moves
        // (MoveForgeDrag restores it under the cursor). Restoring on the
        // press made a double-click restore instead of toggling.
        manualWindowDrag=true;manualDragRoot=anchor;movingSnapGroupAsUnit=true;
        manualDragGroupLocations=new Dictionary<ForgeWindow,Rectangle>();
        foreach(ForgeWindow member in SnapGroup(anchor))manualDragGroupLocations[member]=member.Bounds;
        // Always snapshot both the grabbed pane and main toolbar explicitly;
        // the entire group then follows one delta from this frozen layout.
        manualDragGroupLocations[this]=this.Bounds;
        activeSnapGroupSnapshot=manualDragGroupLocations;
        ForgeWindow toolbar=FindLayoutWindow("sidebar-main");
        if(toolbar!=null&&!toolbar.IsDisposed&&InSameSnapGroup(this,toolbar))
            manualDragGroupLocations[toolbar]=toolbar.Bounds;
        manualDragCursorStart=Cursor.Position;
        manualDragWindowStart=anchor.Bounds;
        CloseGroupDragPicture();dragGroupStartAnchor=anchor.Bounds;
        draggingWindow=anchor;draggingBounds=anchor.Bounds;anchor.dragStartBounds=anchor.Bounds;
        anchor.pendingSnap=null;anchor.detachedFrom=anchor.attachedTo;anchor.clearedOldAnchor=false;
        anchor.attachedTo=null;anchor.ownEdge=null;anchor.targetEdge=null;
        HideSnapGhost();InvalidateAllNodeFrames();
        if(forgeTitleBar!=null)forgeTitleBar.Capture=true;
    }
    private void MoveForgeDrag()
    {
        if(!manualWindowDrag)return;
        if(Control.MouseButtons!=MouseButtons.Left){FinishForgeDrag();return;}
        Point now=Cursor.Position;
        ForgeWindow anchor=manualDragRoot==null?this:manualDragRoot;
        if(anchor.WindowState==FormWindowState.Maximized){
            Size threshold=SystemInformation.DragSize;
            if(Math.Abs(now.X-manualDragCursorStart.X)<threshold.Width&&
               Math.Abs(now.Y-manualDragCursorStart.Y)<threshold.Height)return;
            // Restore under the cursor, keeping the grab point proportional.
            double ratio=anchor.Width>0?(manualDragCursorStart.X-anchor.Left)/(double)anchor.Width:0.5;
            int grabY=manualDragCursorStart.Y-anchor.Top;
            anchor.WindowState=FormWindowState.Normal;
            anchor.Location=new Point(now.X-(int)(anchor.Width*ratio),now.Y-grabY);
            manualDragCursorStart=now;manualDragWindowStart=anchor.Bounds;
            draggingBounds=anchor.Bounds;anchor.dragStartBounds=anchor.Bounds;
            manualDragGroupLocations=new Dictionary<ForgeWindow,Rectangle>();
            foreach(ForgeWindow member in SnapGroup(anchor))manualDragGroupLocations[member]=member.Bounds;
            manualDragGroupLocations[anchor]=anchor.Bounds;
            activeSnapGroupSnapshot=manualDragGroupLocations;
            return;
        }
        Point next=new Point(manualDragWindowStart.X+now.X-manualDragCursorStart.X,
            manualDragWindowStart.Y+now.Y-manualDragCursorStart.Y);
        Point delta=new Point(next.X-manualDragWindowStart.X,next.Y-manualDragWindowStart.Y);
        if(groupDragPicture==null&&(delta.X!=0||delta.Y!=0)&&manualDragGroupLocations!=null&&manualDragGroupLocations.Count>1)
            ShowGroupDragPicture(manualDragGroupLocations);
        MoveGroupDragPicture(delta);
        movingAttached=true;
        try{
            if(manualDragGroupLocations!=null)
                MoveSnapGroupBatch(manualDragGroupLocations,delta);
            else if(anchor.Location!=next)anchor.Location=next;
        }finally{movingAttached=false;}
        draggingBounds=anchor.Bounds;
        anchor.UpdateDetachClearance(draggingBounds);
        anchor.pendingSnap=anchor.FindSnapCandidate(draggingBounds,SnapReach);
        ShowSnapGhost(anchor.pendingSnap,draggingBounds.Size);
        InvalidateAllNodeFrames();
    }
    private void FinishForgeDrag()
    {
        if(!manualWindowDrag)return;
        manualWindowDrag=false;
        movingSnapGroupAsUnit=false;
        if(forgeTitleBar!=null)forgeTitleBar.Capture=false;
        ForgeWindow anchor=manualDragRoot==null?this:manualDragRoot;
        // A drop that snaps keeps its preview until the orange cover is up
        // (picturing the windows takes a few frames); hidden first, the
        // preview blinked off before the snap.
        bool snapping=anchor.WindowState==FormWindowState.Normal&&anchor.pendingSnap!=null;
        if(!snapping)HideSnapGhost();
        if(anchor.WindowState==FormWindowState.Normal)
            anchor.TryDockAfterDrag(anchor.pendingSnap);
        if(snapping)HideSnapGhost();
        anchor.pendingSnap=null;anchor.detachedFrom=null;anchor.clearedOldAnchor=false;manualDragRoot=null;
        manualDragGroupLocations=null;activeSnapGroupSnapshot=null;
        if(draggingWindow==anchor)draggingWindow=null;
        RefreshSnapGroupVisual(anchor);
        InvalidateAllNodeFrames();UpdateWorkshopBar();
        // A snap on drop may have moved the group: the picture jumps with it
        // and lifts once the windows have repainted underneath.
        if(groupDragPicture!=null){
            if(dragGroupStartAnchor!=Rectangle.Empty)
                MoveGroupDragPicture(new Point(anchor.Left-dragGroupStartAnchor.X,anchor.Top-dragGroupStartAnchor.Y));
            ReleaseGroupDragPicture(160);
        }
        dragGroupStartAnchor=Rectangle.Empty;
    }
    private static Rectangle dragGroupStartAnchor=Rectangle.Empty;
    // Forge-owned resize grips. Every Forge window and toolbar resizes from
    // its frame band through these controls. The whole gesture is handled
    // inside Forge, so the Windows sizing loop (and its snapping) never
    // controls the resize; the same Forge constraints as native sizing still
    // clamp the result and coordinate the snap group.
    private void InitializeForgeResizeGrips()
    {
        // Diagonal (corner) resizing is disabled by design: Forge windows
        // resize on their four edges only. Corner grips would resize on two
        // axes at once, so they are never created.
        // No corner grips: diagonal resizing is not offered (the corner
        // grips covered the title bar's orange corners).
        int[] edges=new int[]{WMSZ_TOP,WMSZ_BOTTOM,WMSZ_LEFT,WMSZ_RIGHT};
        foreach(int edge in edges){
            int gripEdge=edge;
            Panel grip=new Panel();
            grip.Tag=gripEdge;grip.BackColor=Color.Transparent;grip.Cursor=CursorForResizeEdge(gripEdge);
            grip.Name="forge-resize-edge";
            grip.MouseDown+=delegate(object sender,MouseEventArgs e){
                if(e.Button==MouseButtons.Left)BeginForgeResize(gripEdge,(Control)sender);
            };
            forgeResizeGrips.Add(grip);
            Controls.Add(grip);
        }
        LayoutForgeResizeGrips();
        BringForgeResizeGripsToFront();
        ClientSizeChanged+=delegate{LayoutForgeResizeGrips();if(rimBarShown)PlaceRimBars();};
        PaddingChanged+=delegate{if(rimBarShown)PlaceRimBars();};
        // Snapped edges drop their frame band (windows butt directly together);
        // the grips follow so the orange bar always matches the visible frame.
        PaddingChanged+=delegate{LayoutForgeResizeGrips();};
    }
    private void BringForgeResizeGripsToFront()
    {
        // window-ready raises the WebView and native title bar after loading;
        // restore the resize overlays last so their orange corners remain
        // visible and interactive over both surfaces.
        foreach(Panel grip in forgeResizeGrips)
            if(grip!=null&&!grip.IsDisposed)grip.BringToFront();
        // The rim scrollbars sit above the grips (the pointer passes through).
        if(rimBarV!=null&&!rimBarV.IsDisposed)rimBarV.BringToFront();
        if(rimBarH!=null&&!rimBarH.IsDisposed)rimBarH.BringToFront();
        if(rimMirror!=null&&!rimMirror.IsDisposed)rimMirror.BringToFront();
    }
    private void LayoutForgeResizeGrips()
    {
        if(forgeResizeGrips.Count==0)return;
        int width=ClientSize.Width,height=ClientSize.Height;
        // Keep a narrow Forge-owned hit area on every edge, including edges
        // where snapped windows touch and the normal frame padding is zero.
        // These controls handle resizing internally; Windows never owns the
        // resize gesture. On floating edges they match the orange frame band.
        int bandLeft=Math.Max(ResizeGripThickness,Padding.Left);
        int bandRight=Math.Max(ResizeGripThickness,Padding.Right);
        int bandTop=Math.Max(ResizeGripThickness,Padding.Top);
        int bandBottom=Math.Max(ResizeGripThickness,Padding.Bottom);
        bool corners=DiagonalResizeAllowed();
        int cz=ResizeGripThickness*4;
        foreach(Panel grip in forgeResizeGrips){
            int edge=(int)grip.Tag;
            if(IsCornerSizingEdge(edge)){
                grip.Visible=corners;
                int cx=IsRightSizingEdge(edge)?Math.Max(0,width-cz):0,cy=IsBottomSizingEdge(edge)?Math.Max(0,height-cz):0;
                grip.SetBounds(cx,cy,cz,cz);
                continue;
            }
            bool sideEdge=IsLeftSizingEdge(edge)||IsRightSizingEdge(edge);
            int x=IsRightSizingEdge(edge)?Math.Max(0,width-bandRight):0;
            int y=IsBottomSizingEdge(edge)?Math.Max(0,height-bandBottom):0;
            // With corner resizing disabled, side grips run the full height so
            // the corners belong to the nearest vertical edge, and the top and
            // bottom grips span the width between the side frame bands.
            int gripWidth=sideEdge?(IsLeftSizingEdge(edge)?bandLeft:bandRight):
                Math.Max(0,width-bandLeft-bandRight);
            int gripHeight=sideEdge?height:
                (IsTopSizingEdge(edge)?bandTop:bandBottom);
            if(!sideEdge)x=bandLeft;
            grip.SetBounds(x,y,Math.Max(0,gripWidth),Math.Max(0,gripHeight));
        }
    }
    private static bool handingEdge;
    private static int OppositeSizingEdge(int edge)
    {
        if(edge==WMSZ_LEFT)return WMSZ_RIGHT;if(edge==WMSZ_RIGHT)return WMSZ_LEFT;
        if(edge==WMSZ_TOP)return WMSZ_BOTTOM;return WMSZ_TOP;
    }
    // The snapped window sharing this window's edge (the most overlap).
    private ForgeWindow NeighbourAcross(int edge)
    {
        Rectangle me=Bounds;ForgeWindow best=null;int most=0;
        foreach(ForgeWindow w in SnapGroup(this)){
            if(w==this||w.IsDisposed||!w.Visible||w.WindowState!=FormWindowState.Normal)continue;
            Rectangle b=w.Bounds;bool touch;int overlap;
            if(edge==WMSZ_LEFT||edge==WMSZ_RIGHT){
                touch=edge==WMSZ_LEFT?Math.Abs(b.Right-me.Left)<=2:Math.Abs(b.Left-me.Right)<=2;
                overlap=Math.Min(b.Bottom,me.Bottom)-Math.Max(b.Top,me.Top);
            }else{
                touch=edge==WMSZ_TOP?Math.Abs(b.Bottom-me.Top)<=2:Math.Abs(b.Top-me.Bottom)<=2;
                overlap=Math.Min(b.Right,me.Right)-Math.Max(b.Left,me.Left);
            }
            if(touch&&overlap>most){most=overlap;best=w;}
        }
        return best;
    }
    private static bool IsCornerSizingEdge(int edge){return edge==WMSZ_TOPLEFT||edge==WMSZ_TOPRIGHT||edge==WMSZ_BOTTOMLEFT||edge==WMSZ_BOTTOMRIGHT;}
    // Diagonal resizing everywhere, snapped or not: the snap constraints
    // reflow the group on each axis the corner moves.
    private bool DiagonalResizeAllowed(){return false;}
    // Whether this window may resize from one plain edge (a snapped pane
    // never resizes from the edge it is attached with, and the second
    // row's leftmost pane never from its left bar).
    private bool EdgeResizable(int edge)
    {
        if(IsToolbarWindow(LayoutId))return true;
        if(edge==AttachedSizingEdge(this))return false;
        if(edge==WMSZ_LEFT&&IsLeftmostSecondRowMember(this))return false;
        return true;
    }
    private static Cursor CursorForResizeEdge(int edge)
    {
        if(edge==WMSZ_LEFT||edge==WMSZ_RIGHT)return Cursors.SizeWE;
        if(edge==WMSZ_TOP||edge==WMSZ_BOTTOM)return Cursors.SizeNS;
        if(edge==WMSZ_TOPLEFT||edge==WMSZ_BOTTOMRIGHT)return Cursors.SizeNWSE;
        return Cursors.SizeNESW;
    }
    private DateTime resizeAnimBegan=DateTime.MinValue;
    private void RecoverStaleResize()
    {
        // This is called on a fresh mouse press, so no earlier drag can still
        // be holding the button.
        if(forgeResizeActive){
            Trace("Recovering a resize gesture that never ended");
            forgeResizeActive=false;Capture=false;
            MouseMove-=ForgeResizeMouseMove;MouseUp-=ForgeResizeMouseUp;
            CloseDragPreview();FinishForgeResize();
        }
        if(resizeAnimTimer==null&&resizeLayer==null&&dragLayer!=null)CloseDragPreview();
        if((resizeAnimTimer!=null||resizeLayer!=null)&&resizeAnimBegan!=DateTime.MinValue&&
           (DateTime.UtcNow-resizeAnimBegan).TotalMilliseconds>1500){
            Trace("Recovering a resize animation that never finished");
            StopResizeAnimation(true);
        }
    }
    private void BeginForgeResize(int edge,Control grip)
    {
        if(!TopLevel||WindowState!=FormWindowState.Normal)return;
        if(IsCornerSizingEdge(edge)){
            if(!DiagonalResizeAllowed())return;
            // A corner on an attached side resizes along the free axis only.
            int h=IsLeftSizingEdge(edge)?WMSZ_LEFT:WMSZ_RIGHT,v=IsTopSizingEdge(edge)?WMSZ_TOP:WMSZ_BOTTOM;
            bool hOk=EdgeResizable(h),vOk=EdgeResizable(v);
            if(!hOk&&!vOk)return;
            if(!hOk)edge=v;else if(!vOk)edge=h;
        }
        // A snapped pane does not resize from the frame band it is attached
        // with: adjusting that shared edge belongs to the anchoring toolbar
        // or pane, whose own grip still reflows the group. The pane's far
        // outside bars keep resizing normally.
        // Grabbing it moves the shared edge from the other side instead, the
        // same joint resize as dragging the toolbar's edge: both windows
        // resize together.
        if(!IsToolbarWindow(LayoutId)&&edge==AttachedSizingEdge(this)){
            if(handingEdge)return;
            ForgeWindow across=NeighbourAcross(edge);
            if(across!=null&&across!=this){
                handingEdge=true;
                try{across.BeginForgeResize(OppositeSizingEdge(edge),grip);}finally{handingEdge=false;}
            }
            return;
        }
        // The second row's left boundary is owned by the row, not by its
        // first pane: the leftmost below-toolbar pane never resizes from its
        // leftmost bar, so the second row keeps its alignment with the
        // toolbar's left edge. Its right bar still adjusts its width.
        if(!IsToolbarWindow(LayoutId)&&edge==WMSZ_LEFT&&IsLeftmostSecondRowMember(this))return;
        // Leftovers of a gesture that ended without its mouse-up, or of an
        // animation that never finished, must not block resizing for good.
        foreach(ForgeWindow member in SnapGroup(this))if(!member.IsDisposed)member.RecoverStaleResize();
        if(forgeResizeActive)return;
        // While any window of the group is still resizing (dragging or
        // animating), no other resize starts in that group: it would cut the
        // running animation off (flash).
        if(ResizeInProgress)return;
        foreach(ForgeWindow member in SnapGroup(this))
            if(member!=this&&!member.IsDisposed&&member.ResizeInProgress)return;
        StopResizeAnimation(true);
        CloseDragPreview();
        Trace("Forge resize begin edge="+edge+" bounds="+Bounds.ToString());
        nativeResizeActive=false;nativeWindowMoveActive=false;pendingSnap=null;
        HideSnapGhost();
        // Forge owns the whole gesture: capture the mouse here and stream
        // sizes through the same constraints the WM_SIZING path applies.
        // Windows' native sizing loop never runs, so the OS can no longer
        // resize a Forge window with its own loop and preview chrome.
        forgeResizeActive=true;forgeResizeEdge=edge;
        forgeResizeStartBounds=Bounds;forgeResizeStartCursor=Cursor.Position;
        forgeResizeTarget=Bounds;
        // No orange resize cover any more: the window stays still while the
        // edge is dragged (the outline previews the size), so switching the
        // header, bars and corners to orange and back only caused flashes.
        Capture=true;
        MouseMove+=ForgeResizeMouseMove;
        MouseUp+=ForgeResizeMouseUp;
    }
    private void ForgeResizeMouseMove(object sender,MouseEventArgs e)
    {
        if(!forgeResizeActive||IsDisposed||!IsHandleCreated)return;
        // Rebuild the proposed frame from the gesture start every move so a
        // clamped step never drifts into the following ones.
        NativeRect proposed=ForgeProposedResizeRect(forgeResizeEdge,
            forgeResizeStartBounds,forgeResizeStartCursor,Cursor.Position);
        previewPeerBounds.Clear();
        constrainPreviewOnly=true;
        try{
            ApplyForgeResizeConstraints(ref proposed,forgeResizeEdge);
            // A window carried down or to the left never goes further than
            // its own size: past that its old and new spots would no longer
            // touch (empty space between, and it would show twice). The
            // edge stops there instead.
            for(int pass=0;pass<3;pass++){
                int excess=0;
                foreach(var entry in previewPeerBounds){
                    Rectangle was=entry.Key.Bounds,at=entry.Value;
                    if(at.Size!=was.Size)continue;
                    if(at.Left==was.Left&&at.Top>was.Top)excess=Math.Max(excess,at.Top-was.Top-was.Height);
                    else if(at.Top==was.Top&&at.Left<was.Left)excess=Math.Max(excess,was.Left-at.Left-was.Width);
                }
                if(excess<=0)break;
                if(forgeResizeEdge==WMSZ_TOP)proposed.Top-=excess;
                else if(forgeResizeEdge==WMSZ_BOTTOM)proposed.Bottom-=excess;
                else if(forgeResizeEdge==WMSZ_LEFT)proposed.Left+=excess;
                else break;
                previewPeerBounds.Clear();
                ApplyForgeResizeConstraints(ref proposed,forgeResizeEdge);
            }
        }
        finally{constrainPreviewOnly=false;}
        Rectangle target=proposed.Bounds;
        AlignPeersToEdge(target);
        if(target==forgeResizeTarget)return;
        forgeResizeTarget=target;
        // Preview only: the window (and its WebView) does not redraw until
        // the edge is released.
        if(target==Bounds){
            if(dragLayer!=null)dragLayer.Window.HideOverlay();
            foreach(ResizeLayer peerLayer in dragPeerLayers.Values)peerLayer.Window.HideOverlay();
            HideGroupComposite();
            return;
        }
        ShowDragPreview(target);
    }
    // Synchronously repaint only Forge's own chrome: the form background
    // (frame band), the edge grips, the title-bar cover and corner fills.
    // The WebView is deliberately excluded; it renders in its own process.
    private void PaintResizeChromeNow(){PaintResizeChromeNow(true);}
    // now=false: only marked for repainting (it happens with the next
    // paint, while the window is still hidden under its cover).
    private void PaintResizeChromeNow(bool now)
    {
        if(IsDisposed||!IsHandleCreated)return;
        try{
            Invalidate(false);if(now)Update();
            foreach(Panel grip in forgeResizeGrips)
                if(grip!=null&&!grip.IsDisposed){grip.Invalidate();if(now)grip.Update();}
            foreach(Control fill in new Control[]{bottomLeftCorner,bottomRightCorner,resizeCover})
                if(fill!=null&&!fill.IsDisposed){fill.Invalidate();if(now)fill.Update();}
        }catch(Exception error){Trace("Resize chrome repaint unavailable: "+error.Message);}
    }
    private void ForgeResizeMouseUp(object sender,MouseEventArgs e)
    {
        if(!forgeResizeActive||e.Button!=MouseButtons.Left)return;
        Trace("Forge resize up neighbours="+dragPeerLayers.Count);
        forgeResizeActive=false;
        Capture=false;
        MouseMove-=ForgeResizeMouseMove;
        MouseUp-=ForgeResizeMouseUp;
        // The preview stays until the animation's first frame covers it.
        // Glide from the old frame to the previewed one now that the drag is over.
        Rectangle target=forgeResizeTarget;
        if(!target.IsEmpty)target=FitOneScreen(target);
        if(!target.IsEmpty&&target!=Bounds){AnimateResizeTo(target);return;}
        CloseDragPreview();
        FinishForgeResize();
    }
    // ---- Resize animation -------------------------------------------------
    // Every overlay is a per-pixel-alpha layered window updated with
    // UpdateLayeredWindow: picture, size and position change in one atomic
    // step, so nothing is ever erased or shown half-painted (ordinary windows
    // resized each frame flash their background first).
    private sealed class LayeredOverlay : Form {
        protected override bool ShowWithoutActivation {get {return true;}}
        protected override CreateParams CreateParams {
            get {CreateParams cp=base.CreateParams;
                 cp.ExStyle|=0x00080000|0x00000020|0x00000080|0x08000000;return cp;}
        }
        private bool shown;
        public LayeredOverlay(){
            FormBorderStyle=FormBorderStyle.None;ShowInTaskbar=false;
            StartPosition=FormStartPosition.Manual;TopMost=true;Enabled=false;
        }
        protected override void WndProc(ref Message m){
            if(m.Msg==0x0084){m.Result=(IntPtr)(-1);return;}
            base.WndProc(ref m);
        }
        // frame must be Format32bppPArgb.
        // The DIB handed to UpdateLayeredWindow, kept while the size stays.
        private IntPtr cachedDib=IntPtr.Zero,cachedBits=IntPtr.Zero;private int cachedW,cachedH;
        protected override void Dispose(bool disposing){
            if(cachedDib!=IntPtr.Zero){DeleteObject(cachedDib);cachedDib=IntPtr.Zero;}
            base.Dispose(disposing);
        }
        public void Present(Bitmap frame,Point location){
            IntPtr hwnd=Handle;
            int w=frame.Width,h=frame.Height;
            IntPtr screen=GetDC(IntPtr.Zero),mem=CreateCompatibleDC(screen),old=IntPtr.Zero;
            try{
                if(cachedDib==IntPtr.Zero||cachedW!=w||cachedH!=h){
                    if(cachedDib!=IntPtr.Zero){DeleteObject(cachedDib);cachedDib=IntPtr.Zero;}
                    var bmi=new BitmapInfoHeader();bmi.Size=40;bmi.Width=w;bmi.Height=-h;bmi.Planes=1;bmi.BitCount=32;
                    cachedDib=CreateDIBSection(screen,ref bmi,0,out cachedBits,IntPtr.Zero,0);
                    cachedW=w;cachedH=h;
                }
                IntPtr dib=cachedDib,bits=cachedBits;
                if(dib==IntPtr.Zero)return;
                var data=frame.LockBits(new Rectangle(0,0,w,h),System.Drawing.Imaging.ImageLockMode.ReadOnly,
                    System.Drawing.Imaging.PixelFormat.Format32bppPArgb);
                try{
                    // One block move when the rows are packed (always for
                    // 32-bit pictures), row by row otherwise.
                    if(data.Stride==w*4)CopyMemory(bits,data.Scan0,new UIntPtr((uint)(w*4*h)));
                    else for(int y=0;y<h;y++)CopyMemory(IntPtr.Add(bits,y*w*4),IntPtr.Add(data.Scan0,y*data.Stride),new UIntPtr((uint)(w*4)));
                }finally{frame.UnlockBits(data);}
                old=SelectObject(mem,dib);
                Point dst=location,src=Point.Empty;Size size=new Size(w,h);
                var blend=new BlendFunction();blend.Op=0;blend.Flags=0;blend.Alpha=Opaque?(byte)255:Alpha;blend.Format=1;
                UpdateLayeredWindow(hwnd,screen,ref dst,ref size,mem,ref src,0,ref blend,Opaque?4:2);
            }finally{
                if(old!=IntPtr.Zero)SelectObject(mem,old);
                DeleteDC(mem);ReleaseDC(IntPtr.Zero,screen);
            }
            // Re-assert topmost every frame: resizing or raising Forge's own
            // windows must never bring them in front of the cover. Layers
            // stacked together (ManualOrder) are ordered by their owner once
            // per frame instead: raising each as it draws swapped them twice
            // a frame, and the wrong one showed on top in between (flicker).
            bool first=!shown;shown=true;
            if(first||!ManualOrder)Raise();
        }
        public bool ManualOrder;
        // Whole-overlay opacity, applied by the compositor (no pixel work).
        public byte Alpha=255;
        public void SetAlpha(byte a){
            Alpha=a;if(!shown||!IsHandleCreated)return;
            var b=new BlendFunction();b.Op=0;b.Flags=0;b.Alpha=a;b.Format=1;
            UpdateLayeredWindowAlpha(Handle,IntPtr.Zero,IntPtr.Zero,IntPtr.Zero,IntPtr.Zero,IntPtr.Zero,0,ref b,2);
        }
        // Shown as-is, alpha ignored (a screen picture: no per-pixel fix-up).
        public bool Opaque;
        public void Raise(){if(ManualOrder)return;if(IsHandleCreated)SetWindowPos(Handle,new IntPtr(-1),0,0,0,0,0x0001|0x0002|0x0010|0x0040);}
        // Puts this overlay directly below `upper` without moving `upper`.
        public void PlaceBelow(LayeredOverlay upper){
            if(ManualOrder)return;
            if(IsHandleCreated&&upper!=null&&upper.IsHandleCreated)
                SetWindowPos(Handle,upper.Handle,0,0,0,0,0x0001|0x0002|0x0010);
        }
        public void HideOverlay(){if(shown&&IsHandleCreated){shown=false;ShowWindow(Handle,0);}}
    }
    [StructLayout(LayoutKind.Sequential)]
    private struct BitmapInfoHeader{public int Size,Width,Height;public short Planes,BitCount;public int Compression,SizeImage,XPels,YPels,ClrUsed,ClrImportant;}
    [StructLayout(LayoutKind.Sequential,Pack=1)]
    private struct BlendFunction{public byte Op,Flags,Alpha,Format;}
    [DllImport("user32.dll")] private static extern IntPtr GetDC(IntPtr hwnd);
    [DllImport("user32.dll")] private static extern uint GetWindowThreadProcessId(IntPtr hwnd,out uint pid);
    [DllImport("user32.dll")] private static extern int ReleaseDC(IntPtr hwnd,IntPtr dc);
    [DllImport("gdi32.dll")] private static extern IntPtr CreateCompatibleDC(IntPtr dc);
    [DllImport("gdi32.dll")] private static extern bool DeleteDC(IntPtr dc);
    [DllImport("gdi32.dll")] private static extern IntPtr SelectObject(IntPtr dc,IntPtr obj);
    [DllImport("gdi32.dll")] private static extern bool DeleteObject(IntPtr obj);
    [DllImport("gdi32.dll")] private static extern IntPtr CreateDIBSection(IntPtr dc,ref BitmapInfoHeader bmi,uint usage,out IntPtr bits,IntPtr section,uint offset);
    [DllImport("user32.dll")] private static extern bool UpdateLayeredWindow(IntPtr hwnd,IntPtr dst,ref Point pos,ref Size size,IntPtr src,ref Point srcPos,int key,ref BlendFunction blend,int flags);
    [DllImport("user32.dll",EntryPoint="UpdateLayeredWindow")] private static extern bool UpdateLayeredWindowAlpha(IntPtr hwnd,IntPtr dst,IntPtr pos,IntPtr size,IntPtr src,IntPtr srcPos,int key,ref BlendFunction blend,int flags);
    [DllImport("user32.dll")] private static extern bool SetWindowPos(IntPtr hwnd,IntPtr after,int x,int y,int cx,int cy,uint flags);
    [DllImport("user32.dll")] private static extern bool ShowWindow(IntPtr hwnd,int cmd);
    [DllImport("kernel32.dll",EntryPoint="RtlMoveMemory")] private static extern void CopyMemory(IntPtr dest,IntPtr src,UIntPtr count);
    [DllImport("user32.dll")]
    private static extern bool PrintWindow(IntPtr hwnd,IntPtr hdc,uint flags);

    // Draws one frame of a window picture: the old picture split at the
    // dragged edge (both parts at real size, never stretched), the orange
    // that fades into newly revealed space, and the crossfade to the
    // redrawn window's picture.
    private sealed class ResizeFrame {
        public Bitmap Image,NewImage;
        public double Blend,Reveal;
        // Side being dragged (WMSZ edge) or 0. Strip pixels at that edge
        // (outer bar, corner chamfer) travel with it; header rows use the
        // wider TitleStrip so the caption buttons travel too.
        public int Side,Strip,TitleStrip,TitleTop,TitleBottom;
        // The orange is queued while the window picture is drawn and painted
        // on top afterwards, so effects on the picture never touch it.
        private bool deferOrange;
        private readonly List<object[]> queuedOrange=new List<object[]>();
        private void Orange(Graphics g,Rectangle block,int side,int fade){
            if(deferOrange)queuedOrange.Add(new object[]{block,side,fade});
            else FillGrowBlock(g,block,side,fade);
        }
        private static int[] ReadPixels(Bitmap bmp){int[] px=null;return ReadPixels(bmp,ref px);}
        // Into a kept array (no 4 MB allocation, and no garbage, per frame).
        private static int[] ReadPixels(Bitmap bmp,ref int[] px){
            var rect=new Rectangle(0,0,bmp.Width,bmp.Height);
            var data=bmp.LockBits(rect,System.Drawing.Imaging.ImageLockMode.ReadOnly,System.Drawing.Imaging.PixelFormat.Format32bppPArgb);
            if(px==null||px.Length!=bmp.Width*bmp.Height)px=new int[bmp.Width*bmp.Height];
            try{for(int y=0;y<bmp.Height;y++)Marshal.Copy(IntPtr.Add(data.Scan0,y*data.Stride),px,y*bmp.Width,bmp.Width);}
            finally{bmp.UnlockBits(data);}
            return px;
        }
        private static void WritePixels(Bitmap bmp,int[] px){
            var rect=new Rectangle(0,0,bmp.Width,bmp.Height);
            var data=bmp.LockBits(rect,System.Drawing.Imaging.ImageLockMode.WriteOnly,System.Drawing.Imaging.PixelFormat.Format32bppPArgb);
            try{for(int y=0;y<bmp.Height;y++)Marshal.Copy(px,y*bmp.Width,IntPtr.Add(data.Scan0,y*data.Stride),bmp.Width);}
            finally{bmp.UnlockBits(data);}
        }
        // Fast box blur along one axis only (premultiplied ARGB, in place).
        private static void BoxAxis(int[] px,int w,int h,int r,bool horizontal){
            if(r<1)return;
            int lines=horizontal?h:w,len=horizontal?w:h,step=horizontal?1:w,div=2*r+1;
            int[] line=new int[len];
            for(int l=0;l<lines;l++){
                int start=horizontal?l*w:l;
                for(int i=0;i<len;i++)line[i]=px[start+i*step];
                int sa=0,sr=0,sg=0,sb=0;
                for(int i=-r;i<=r;i++){int c=line[i<0?0:i>=len?len-1:i];sa+=(c>>24)&255;sr+=(c>>16)&255;sg+=(c>>8)&255;sb+=c&255;}
                for(int i=0;i<len;i++){
                    px[start+i*step]=((sa/div)<<24)|((sr/div)<<16)|((sg/div)<<8)|(sb/div);
                    int oi=i-r,ni=i+r+1;
                    int o=line[oi<0?0:oi],n=line[ni>=len?len-1:ni];
                    sa+=((n>>24)&255)-((o>>24)&255);sr+=((n>>16)&255)-((o>>16)&255);
                    sg+=((n>>8)&255)-((o>>8)&255);sb+=(n&255)-(o&255);
                }
            }
        }
        // 0..1: motion smear of the window picture along the resize axis
        // (the orange is never smeared). Hides words and buttons being cut
        // at the moving edge or swapped between layouts.
        public float Smear;
        public const int MaxSmear=48;
        public int InsetLeft=7,InsetRight=7,InsetTop=7,InsetBottom=20;
        // Window picture only (orange queued, not drawn), smeared if asked.
        private void RenderContent(Graphics g,int W,int H){
            queuedOrange.Clear();
            int radius=(int)Math.Round(MaxSmear*Math.Min(1f,Smear));
            if(radius<2||W<16||H<16){deferOrange=true;try{Render(g,W,H);}finally{deferOrange=false;}return;}
            bool horizontal=!(Side==WMSZ_TOP||Side==WMSZ_BOTTOM);
            if(smearContent==null||smearContent.Width!=W||smearContent.Height!=H){
                if(smearContent!=null)smearContent.Dispose();
                smearContent=new Bitmap(W,H,System.Drawing.Imaging.PixelFormat.Format32bppPArgb);
            }
            Bitmap content=smearContent;
            using(Graphics c=Graphics.FromImage(content)){
                c.CompositingMode=System.Drawing.Drawing2D.CompositingMode.SourceCopy;c.Clear(Color.Transparent);
                c.CompositingMode=System.Drawing.Drawing2D.CompositingMode.SourceOver;
                var sw0=System.Diagnostics.Stopwatch.StartNew();
                deferOrange=true;try{Render(c,W,H);}finally{deferOrange=false;}
                ProfileRender+=sw0.Elapsed.TotalMilliseconds;
            }
            var sw1=System.Diagnostics.Stopwatch.StartNew();
            // Quarter resolution along the axis (4-pixel averages), three box
            // passes (smooth, close to a Gaussian smear), then linear
            // interpolation back to full size; all on the pixel arrays.
            int[] full=ReadPixels(content,ref smearFull);
            // Only the inside of the window is smeared: the frame bars and
            // corner triangles stay exactly as they are (no orange bleeding
            // into the content, no crisp band beside the bar).
            int x0=Math.Min(W-1,InsetLeft),x1=Math.Max(x0+1,W-InsetRight),y0=Math.Min(H-1,InsetTop),y1=Math.Max(y0+1,H-InsetBottom);
            int len=horizontal?x1-x0:y1-y0,lineFrom=horizontal?y0:x0,lineTo=horizontal?y1:x1;
            int step=horizontal?1:W,lineStep=horizontal?W:1,origin=horizontal?x0:y0*W;
            int lines=lineTo-lineFrom;
            if(len>=8&&lines>0){
            int slen=Math.Max(2,len/4);
            if(smearSmallPx==null||smearSmallPx.Length!=slen*lines)smearSmallPx=new int[slen*lines];
            int[] small=smearSmallPx;
            // Where each full-size pixel samples the small row (same for
            // every line, so worked out once).
            if(smearMap0==null||smearMap0.Length!=len){smearMap0=new int[len];smearMap1=new int[len];smearMapF=new int[len];}
            for(int j=0;j<len;j++){
                int pos=(j*256+128)/4-128;if(pos<0)pos=0;
                int i0=pos>>8,fr=pos&255;if(i0>=slen-1){i0=slen-1;fr=0;}
                smearMap0[j]=i0;smearMap1[j]=Math.Min(slen-1,i0+1);smearMapF[j]=fr;
            }
            for(int l=0;l<lines;l++){
                int bse=(lineFrom+l)*lineStep+origin;
                for(int i=0;i<slen;i++){
                    int a0=0,r0=0,g0=0,b0=0,cnt=0;
                    for(int j=i*4;j<i*4+4&&j<len;j++){int c=full[bse+j*step];a0+=(c>>24)&255;r0+=(c>>16)&255;g0+=(c>>8)&255;b0+=c&255;cnt++;}
                    small[l*slen+i]=((a0/cnt)<<24)|((r0/cnt)<<16)|((g0/cnt)<<8)|(b0/cnt);
                }
            }
            int r=Math.Max(1,radius/8);
            for(int pass=0;pass<3;pass++)BoxAxis(small,slen,lines,r,true);
            for(int l=0;l<lines;l++){
                int bse=(lineFrom+l)*lineStep+origin,row=l*slen;
                for(int j=0;j<len;j++){
                    int c0=small[row+smearMap0[j]],c1=small[row+smearMap1[j]],fr=smearMapF[j],q=256-fr;
                    if(c0==c1){full[bse+j*step]=c0;continue;}
                    full[bse+j*step]=((((c0>>24)&255)*q+((c1>>24)&255)*fr>>8)<<24)|((((c0>>16)&255)*q+((c1>>16)&255)*fr>>8)<<16)|
                        ((((c0>>8)&255)*q+((c1>>8)&255)*fr>>8)<<8)|(((c0&255)*q+(c1&255)*fr)>>8);
                }
            }
            }
            if(smearSmall==null||smearSmall.Width!=W||smearSmall.Height!=H){
                if(smearSmall!=null)smearSmall.Dispose();
                smearSmall=new Bitmap(W,H,System.Drawing.Imaging.PixelFormat.Format32bppPArgb);
            }
            WritePixels(smearSmall,full);
            ProfileSmear+=sw1.Elapsed.TotalMilliseconds;sw1.Restart();
            {
                var cm=g.CompositingMode;g.CompositingMode=System.Drawing.Drawing2D.CompositingMode.SourceCopy;
                g.DrawImageUnscaled(smearSmall,0,0);g.CompositingMode=cm;
            }
            ProfileCopy+=sw1.Elapsed.TotalMilliseconds;
        }
        private Bitmap smearContent,smearSmall;
        private int[] smearFull,smearSmallPx,smearMap0,smearMap1,smearMapF;
        public static double ProfileRender,ProfileSmear,ProfileCopy,ProfileMotion,ProfileShow,ProfileLayer,ProfileWipe;public static int ProfileSamples;
        // Motion blur for the orange wipe of a grow: the wipe only moves along
        // one axis, so its coverage is drawn into a one-pixel strip at many
        // in-between moments, averaged, and stretched across the window.
        public bool CanWipeMotion{get{return Reveal>0&&NewImage!=null&&Blend>0&&Blend<1&&!Shrinking;}}
        public void RenderWipeMotion(Graphics g,int W,int H,double fromBlend,double toBlend,int samples){
            int side=Side==0?WMSZ_RIGHT:Side,fadeW=GrowFadeWidth(W,H);
            bool horizontal=side==WMSZ_LEFT||side==WMSZ_RIGHT;
            int len=horizontal?W:H;
            double saved=Blend;
            // Content at the current moment (smeared if asked), orange left out.
            try{Blend=toBlend;RenderContent(g,W,H);}finally{queuedOrange.Clear();Blend=saved;}
            int[] sum=new int[len];
            using(Bitmap strip=new Bitmap(horizontal?len:1,horizontal?1:len,System.Drawing.Imaging.PixelFormat.Format32bppPArgb)){
                int[] px=null;
                using(Graphics sg=Graphics.FromImage(strip))
                for(int i=0;i<samples;i++){
                    double b=fromBlend+(toBlend-fromBlend)*(i+1)/(double)samples;
                    double s=b*b*(3-2*b);
                    Rectangle block=WipedBlock(GrowBlock(W,H),side,s,fadeW);
                    Rectangle line=horizontal?new Rectangle(block.X,0,block.Width,1):new Rectangle(0,block.Y,1,block.Height);
                    sg.CompositingMode=System.Drawing.Drawing2D.CompositingMode.SourceCopy;sg.Clear(Color.Transparent);
                    sg.CompositingMode=System.Drawing.Drawing2D.CompositingMode.SourceOver;
                    FillGrowBlock(sg,line,side,fadeW);
                    sg.Flush(System.Drawing.Drawing2D.FlushIntention.Sync);
                    ReadPixels(strip,ref px);
                    for(int x=0;x<len;x++)sum[x]+=(px[x]>>24)&255;
                }
                int[] avg=new int[len];
                for(int x=0;x<len;x++){
                    int a=sum[x]/samples;
                    // Premultiplied orange (255,151,43) at alpha a.
                    avg[x]=(a<<24)|((255*a/255)<<16)|((151*a/255)<<8)|(43*a/255);
                }
                WritePixels(strip,avg);
                var mode=g.InterpolationMode;var offset=g.PixelOffsetMode;
                g.InterpolationMode=System.Drawing.Drawing2D.InterpolationMode.NearestNeighbor;
                g.PixelOffsetMode=System.Drawing.Drawing2D.PixelOffsetMode.Half;
                g.DrawImage(strip,new Rectangle(0,0,W,H),0,0,strip.Width,strip.Height,GraphicsUnit.Pixel);
                g.InterpolationMode=mode;g.PixelOffsetMode=offset;
            }
            PaintFinalCorner(g,W,H);
        }
        public void RenderBlurred(Graphics g,int W,int H){
            if(Smear<=0.02f)Render(g,W,H);
            else{
                RenderContent(g,W,H);
                foreach(object[] o in queuedOrange)FillGrowBlock(g,(Rectangle)o[0],(int)o[1],(int)o[2]);
                queuedOrange.Clear();
            }
            PaintFinalCorner(g,W,H);
        }
        // Grow caused by a neighbour shrinking: faded like that shrink's band
        // (window background -> orange) instead of a solid block.
        public bool FadedGrow;
        // Shrink drawn like a grow, mirrored: solid orange over the strip
        // being cut off (fading into the window), wiped in toward the new
        // edge by Wipe. No picture slide.
        public bool SolidShrink;
        // One rule for every window: its old picture (held) with an orange
        // strip on each edge that moves: out (grow: over the new area) or
        // in (shrink: over the part cut off), fading inward. Wipe clears
        // them: grow strips toward their outer edge, shrink strips in to
        // the new edge. Rectangles are relative to the layer's canvas.
        public bool Delta;public Rectangle DeltaOld,DeltaNew;public Bitmap DeltaPicture;public bool DeltaPictureOld;public int DeltaCut;public double WipePrev;
        // The window's rim scrollbars, at its new size (canvas-relative),
        // drawn over the strips so the orange never cuts them off.
        public Rectangle RimV,RimH;public bool RimVOnPage,RimHOnPage;public Color RimSpot;
        private void DeltaStrip(Graphics g,int side,bool growStrip,int edgeOld,int edgeNew,Rectangle span,int room){
            int len=Math.Abs(edgeNew-edgeOld);if(len<=0)return;
            double s=Math.Max(0,Math.Min(1,Wipe));s=s*s*(3-2*s);
            double sp=Math.Max(0,Math.Min(1,WipePrev));sp=sp*sp*(3-2*sp);
            int keep=(int)Math.Round(len*(1-s));
            // Motion blur: the moving end smears over the distance it
            // travelled since the last frame, trailing where it was.
            int travel=Math.Max(0,(int)Math.Round(len*(s-sp)));
            int fade=(int)Math.Round(Math.Min(GrowFadeFor(len),Math.Max(8,room*3/5))*(1-s));
            if(keep<=0&&fade<=0&&travel<=0)return;
            bool horizontal=side==WMSZ_LEFT||side==WMSZ_RIGHT;
            int a,b;
            // Grow: the part kept is at the outer (new) edge; shrink: at the
            // new edge, reaching out toward the old one.
            if(side==WMSZ_RIGHT||side==WMSZ_BOTTOM){
                if(growStrip){a=edgeNew-keep;b=edgeNew;}else{a=edgeNew;b=edgeNew+keep;}
            }else{
                if(growStrip){a=edgeNew;b=edgeNew+keep;}else{a=edgeNew-keep;b=edgeNew;}
            }
            Rectangle block=horizontal?new Rectangle(a,span.Y,b-a,span.Height):new Rectangle(span.X,a,span.Width,b-a);
            // Grow strips move their inner end, which already fades: the
            // fade lengthens by the travel. Shrink strips move their outer
            // end: a straight ramp trails outward behind it.
            FillGrowBlock(g,block,side,fade+(growStrip?travel:0));
            if(!growStrip&&travel>1){
                bool far=side==WMSZ_RIGHT||side==WMSZ_BOTTOM;
                int r0=far?b:a-travel;
                Rectangle ramp=horizontal?new Rectangle(r0,span.Y,travel,span.Height):new Rectangle(span.X,r0,span.Width,travel);
                Color solid=Color.FromArgb(255,255,151,43),clear=Color.FromArgb(0,255,151,43);
                using(var brush=new System.Drawing.Drawing2D.LinearGradientBrush(Rectangle.Inflate(ramp,1,1),far?solid:clear,far?clear:solid,
                    horizontal?System.Drawing.Drawing2D.LinearGradientMode.Horizontal:System.Drawing.Drawing2D.LinearGradientMode.Vertical))
                    g.FillRectangle(brush,ramp);
            }
        }
        private void ShrinkSlices(Graphics g,Rectangle o,Rectangle n){
            double s=Math.Max(0,Math.Min(1,Wipe));s=s*s*(3-2*s);
            int pw=Math.Min(o.Width,DeltaPicture.Width),ph=Math.Min(o.Height,DeltaPicture.Height);
            int len,keep;
            const int most=40;
            if(n.Left-o.Left>most||o.Right-n.Right>most||o.Bottom-n.Bottom>most||n.Top-o.Top>most)return;
            len=n.Left-o.Left;keep=(int)Math.Round(len*(1-s));
            if(len>0&&keep>0)g.DrawImage(DeltaPicture,new Rectangle(n.Left-keep,o.Y,keep,ph),new Rectangle(0,0,keep,ph),GraphicsUnit.Pixel);
            len=o.Right-n.Right;keep=(int)Math.Round(len*(1-s));
            if(len>0&&keep>0)g.DrawImage(DeltaPicture,new Rectangle(n.Right,o.Y,keep,ph),new Rectangle(pw-keep,0,keep,ph),GraphicsUnit.Pixel);
            len=o.Bottom-n.Bottom;keep=(int)Math.Round(len*(1-s));
            if(len>0&&keep>0)g.DrawImage(DeltaPicture,new Rectangle(o.X,n.Bottom,pw,keep),new Rectangle(0,ph-keep,pw,keep),GraphicsUnit.Pixel);
            len=n.Top-o.Top;keep=(int)Math.Round(len*(1-s));
            if(len>0&&keep>0)g.DrawImage(DeltaPicture,new Rectangle(o.X,n.Top-keep,pw,keep),new Rectangle(0,0,pw,keep),GraphicsUnit.Pixel);
        }
        private void RenderDelta(Graphics g){
            if(!OrangeOnly&&DeltaPicture!=null){
                // The picture's cut corner is see-through; when that corner
                // ends up inside the outline (the window grows past it) it
                // is frame, so orange goes under it.
                if(DeltaCut>0)using(var orange=new SolidBrush(Color.FromArgb(255,151,43)))
                    g.FillPolygon(orange,new Point[]{new Point(DeltaOld.X,DeltaOld.Bottom-DeltaCut-1),new Point(DeltaOld.X,DeltaOld.Bottom),new Point(DeltaOld.X+DeltaCut+1,DeltaOld.Bottom)});
                Part(g,DeltaPicture,DeltaOld.X,DeltaOld.Y,0,0,Math.Min(DeltaOld.Width,DeltaPicture.Width),Math.Min(DeltaOld.Height,DeltaPicture.Height));
            }
            Rectangle o=DeltaOld,n=DeltaNew;
            // Wiping off the real window: the part cut off by a shrink still
            // shows the old window's edge (its rim and what was inside it),
            // sliding in to the new edge, so the first wipe frame matches
            // the drag preview instead of popping to a thick orange band.
            // Only the picture from before the resize (a later capture is the
            // window at its new size: its page would show in the strip), and
            // only for small shrinks, where the pop showed; larger ones wipe
            // plain orange.
            if(OrangeOnly&&DeltaPicture!=null&&DeltaPictureOld)ShrinkSlices(g,o,n);
            if(n.Right!=o.Right)DeltaStrip(g,WMSZ_RIGHT,n.Right>o.Right,o.Right,n.Right,n.Right>o.Right?n:o,n.Width);
            if(n.Left!=o.Left)DeltaStrip(g,WMSZ_LEFT,n.Left<o.Left,o.Left,n.Left,n.Left<o.Left?n:o,n.Width);
            if(n.Bottom!=o.Bottom)DeltaStrip(g,WMSZ_BOTTOM,n.Bottom>o.Bottom,o.Bottom,n.Bottom,n.Bottom>o.Bottom?n:o,n.Height);
            if(n.Top!=o.Top)DeltaStrip(g,WMSZ_TOP,n.Top<o.Top,o.Top,n.Top,n.Top<o.Top?n:o,n.Height);
            RimBarLayer.PaintRimBar(g,RimV,true,RimSpot,RimVOnPage);
            RimBarLayer.PaintRimBar(g,RimH,false,RimSpot,RimHOnPage);
            // The cut corner sits at the outline's own bottom-left. With the
            // picture that is the union; orange only (the real window below)
            // it is the new window plus what is left of its shrink strips,
            // and while those remain the window's own cut corner is inside
            // the outline, so it is frame: orange.
            if(DeltaCut>0){
                int x=Math.Min(o.X,n.X),y=Math.Max(o.Bottom,n.Bottom);
                if(OrangeOnly){
                    double sw=Math.Max(0,Math.Min(1,Wipe));sw=sw*sw*(3-2*sw);
                    int keepL=o.X<n.X?(int)Math.Round((n.X-o.X)*(1-sw)):0;
                    int keepB=o.Bottom>n.Bottom?(int)Math.Round((o.Bottom-n.Bottom)*(1-sw)):0;
                    x=n.X-keepL;y=n.Bottom+keepB;
                    // The real window below is cut at its own corner; while
                    // shrink strips remain, part of that cut is still inside
                    // the outline: the overlay paints it orange (the wedge
                    // below then clears what is outside the outline).
                    if(keepL+keepB>0)using(var orange=new SolidBrush(Color.FromArgb(255,151,43)))
                        g.FillPolygon(orange,new Point[]{new Point(n.X-1,n.Bottom-DeltaCut-2),new Point(n.X+DeltaCut+2,n.Bottom+1),new Point(n.X-1,n.Bottom+1)});
                }
                var mode=g.CompositingMode;g.CompositingMode=System.Drawing.Drawing2D.CompositingMode.SourceCopy;
                using(var clear=new SolidBrush(Color.Transparent))
                    // Everything below-left of the cut's diagonal, not just
                    // its triangle: the motion-blur trail behind a shrink
                    // strip reaches past the outline and showed a square
                    // corner there.
                    g.FillPolygon(clear,new Point[]{new Point(x-4000,y-DeltaCut-4000),new Point(x+DeltaCut+4000,y+4000),new Point(x-4000,y+4000)});
                g.CompositingMode=mode;
            }
        }
        private void SolidShrinkOrange(Graphics g,int W,int H){
            int side=Side==0?WMSZ_RIGHT:Side,len=Horizontal?W:H,fin=Math.Min(len,Final),vac=len-fin;
            if(vac<=0)return;
            double s=Math.Max(0,Math.Min(1,Wipe));s=s*s*(3-2*s);
            int solid=(int)Math.Round(vac*(1-s));
            int fade=(int)Math.Round(Math.Max(Strip+6,GrowFadeFor(vac))*(1-s));
            if(solid<=0&&fade<=0)return;
            Rectangle block;
            // Where the outline's bottom-left corner is now, and the real
            // window's own (cut) corner, for the corner cut in Render.
            if(side==WMSZ_LEFT&&solid>0){shrinkOutlineCorner=new Point(vac-solid,H);shrinkWindowCorner=new Point(vac,H);}
            else if(side==WMSZ_BOTTOM&&solid>0){shrinkOutlineCorner=new Point(0,fin+solid);shrinkWindowCorner=new Point(0,fin);}
            if(side==WMSZ_LEFT)block=new Rectangle(vac-solid,0,solid,H);
            else if(side==WMSZ_TOP)block=new Rectangle(0,vac-solid,W,solid);
            else if(side==WMSZ_BOTTOM)block=new Rectangle(0,fin,W,solid);
            else block=new Rectangle(fin,0,solid,H);
            FillGrowBlock(g,block,side,fade);
        }
        // Fade into the picture at least this wide (a window growing left
        // into a shrinking window's space: the orange runs into its picture).
        public int FadeAtLeast;
        // Release of a grow caused by a neighbour's shrink: the growth area
        // is window background and only the leading edge glows orange (the
        // mirror of the shrinking neighbour's sliding edge; the two meet as
        // one glow at the seam).
        public bool SeamGlow;
        public const int SeamGlowWidth=72;
        // The window's outer corner cut, for pictures drawn the classic way
        // (a snapped neighbour held while another window resizes).
        public int CornerCut;
        private Point shrinkOutlineCorner=new Point(-1,-1),shrinkWindowCorner=new Point(-1,-1);
        public void Render(Graphics g,int W,int H){
            if(Delta){RenderDelta(g);return;}
            shrinkOutlineCorner=new Point(-1,-1);shrinkWindowCorner=new Point(-1,-1);
            RenderClassic(g,W,H);
            // The classic drawing fills the page colour behind the picture,
            // which showed through the picture's see-through cut corner as a
            // dark triangle: clear it again.
            if(CornerCut>0){
                int x=-1,y=H;
                if(shrinkOutlineCorner.X>=0){
                    // A shrink's orange still stands outside the window: the
                    // window's own cut corner is inside the outline (frame,
                    // so orange), and the cut belongs at the outline's corner.
                    // Cut at the layer's first corner instead, the outline
                    // showed a square orange corner and the window's cut a
                    // notch while the edge moved.
                    Point w=shrinkWindowCorner;
                    using(var orange=new SolidBrush(Color.FromArgb(255,151,43)))
                        g.FillPolygon(orange,new Point[]{new Point(w.X-1,w.Y-CornerCut-2),new Point(w.X+CornerCut+2,w.Y+1),new Point(w.X-1,w.Y+1)});
                    x=shrinkOutlineCorner.X;y=shrinkOutlineCorner.Y;
                }
                var mode=g.CompositingMode;g.CompositingMode=System.Drawing.Drawing2D.CompositingMode.SourceCopy;
                using(var clear=new SolidBrush(Color.Transparent))
                    g.FillPolygon(clear,new Point[]{new Point(x-4000,y-CornerCut-4000),new Point(x+CornerCut+4000,y+4000),new Point(x-4000,y+4000)});
                g.CompositingMode=mode;
            }
        }
        private void RenderClassic(Graphics g,int W,int H){
            Color back=Color.FromArgb(17,18,26);
            bool growing=Reveal>0;
            if(!OrangeOnly)using(SolidBrush fill=new SolidBrush(back))g.FillRectangle(fill,0,0,W,H);
            int growSide=Side==0?WMSZ_RIGHT:Side;
            // Grow caused by a neighbour shrinking: the new area mirrors that
            // shrink's band so the two read as one: window background at the
            // new edge, solid orange at the old edge (its bar and corner
            // covered), then the old picture. The reveal crossfades.
            if(growing&&FadedGrow&&!Shrinking){
                Point at=GrowImageAt(W,H);
                int cover=Band+CornerBand,area=Math.Max(0,(Horizontal?W:H)-OldSize);
                // Lined up exactly with the shrinking neighbour's band: clear
                // CornerBand in from the new edge, solid at the old edge, and
                // nothing orange past it. The old picture is drawn whole: its
                // edge is the orange frame, which meets the solid end.
                Rectangle bar,anchor;int toward;
                if(growSide==WMSZ_LEFT){bar=new Rectangle(area,0,cover,H);anchor=new Rectangle(area,0,0,H);toward=WMSZ_RIGHT;}
                else if(growSide==WMSZ_TOP){bar=new Rectangle(0,area,W,cover);anchor=new Rectangle(0,area,W,0);toward=WMSZ_BOTTOM;}
                else if(growSide==WMSZ_BOTTOM){bar=new Rectangle(0,OldSize-cover,W,cover);anchor=new Rectangle(0,OldSize,W,0);toward=WMSZ_TOP;}
                else{bar=new Rectangle(OldSize-cover,0,cover,H);anchor=new Rectangle(OldSize,0,0,H);toward=WMSZ_LEFT;}
                Part(g,Image,at.X,at.Y,0,0,Image.Width,Image.Height);
                if(SeamGlow){
                    Rectangle lead=growSide==WMSZ_LEFT?new Rectangle(0,0,0,H):growSide==WMSZ_TOP?new Rectangle(0,0,W,0)
                        :growSide==WMSZ_BOTTOM?new Rectangle(0,H,W,0):new Rectangle(W,0,0,H);
                    FillGrowBlock(g,lead,growSide,SeamGlowWidth);
                }else if(area>0)FillGrowBlock(g,anchor,toward,Math.Max(8,area-CornerBand));
                if(NewImage!=null&&Blend>0)DrawFaded(g,NewImage,Point.Empty,Blend*Blend*(3-2*Blend));
                return;
            }
            // Shrinking: the old picture is split at the dragged edge so its
            // frame bars and corner triangles travel with the edge (no gap
            // before the new layout appears); the reversed fade (clear at the
            // final edge, solid at the cover's edge) sits over the part being
            // cut off and collapses as the edge slides in.
            if(growing&&Shrinking&&SolidShrink){
                if(Image!=null)Part(g,Image,0,0,0,0,Math.Min(W,Image.Width),Math.Min(H,Image.Height));
                SolidShrinkOrange(g,W,H);
                return;
            }
            if(growing&&Shrinking){
                DrawSlices(g,W,H);
                if(NewImage!=null&&Blend>0){
                    Point newAt=Side==WMSZ_LEFT?new Point(W-NewImage.Width,0):Side==WMSZ_TOP?new Point(0,H-NewImage.Height):Point.Empty;
                    var savedClip=g.Clip;
                    if((Horizontal?W:H)>Final){
                        // Still sliding: the new edge (bar, corner) is not shown
                        // mid-window; the solid band covers that spot on arrival.
                        int b=CornerBand,nw=NewImage.Width,nh=NewImage.Height;
                        Rectangle edge=Side==WMSZ_LEFT?new Rectangle(newAt.X,0,b,H):Side==WMSZ_TOP?new Rectangle(0,newAt.Y,W,b):
                            Side==WMSZ_BOTTOM?new Rectangle(0,nh-b,W,b):new Rectangle(nw-b,0,b,H);
                        g.ExcludeClip(edge);
                    }
                    DrawFaded(g,NewImage,newAt,Blend*Blend*(3-2*Blend));
                    g.Clip=savedClip;
                }
                if(Wipe<1.0){
                    int fade=GrowFadeWidth(W,H);
                    double w=Math.Max(0,Math.Min(1,Wipe));
                    Orange(g,WipedBlock(GrowBlock(W,H),growSide,w*w*(3-2*w),fade),growSide,fade);
                }
                return;
            }
            // Growing: the new layout replaces the old picture in one frame
            // while the orange still covers the changed area; the orange
            // then clears from its inward side out to the edge. No dip to a
            // background, no double image.
            if(growing&&NewImage!=null&&Blend>0){
                if(Blend>=1.0){Part(g,NewImage,0,0,0,0,NewImage.Width,NewImage.Height);return;}
                // Old and new layouts blend smoothly (the top bar rescales
                // and moves on a grow, so a one-frame swap reads as a flash)
                // while the orange clears from its inward side outward.
                Point at=GrowImageAt(W,H);
                double s=Blend*Blend*(3-2*Blend);
                // Zone the orange (solid block plus its fade) covered: only the
                // new layout is drawn there, so the old edge bar never shows
                // through as the orange clears.
                Rectangle zone=CoveredZone(W,H);
                var saved=g.Clip;
                g.ExcludeClip(zone);
                Part(g,Image,at.X,at.Y,0,0,Image.Width,Image.Height);
                using(var attrs=new System.Drawing.Imaging.ImageAttributes()){
                    var matrix=new System.Drawing.Imaging.ColorMatrix();matrix.Matrix33=(float)s;
                    attrs.SetColorMatrix(matrix);
                    g.DrawImage(NewImage,new Rectangle(0,0,NewImage.Width,NewImage.Height),
                        0,0,NewImage.Width,NewImage.Height,GraphicsUnit.Pixel,attrs);
                }
                g.Clip=saved;
                g.SetClip(zone,System.Drawing.Drawing2D.CombineMode.Intersect);
                Part(g,NewImage,0,0,0,0,NewImage.Width,NewImage.Height);
                g.Clip=saved;
                Orange(g,WipedBlock(GrowBlock(W,H),growSide,s,GrowFadeWidth(W,H)),growSide,GrowFadeWidth(W,H));
                return;
            }
            if(growing&&OrangeOnly){
                // The orange clears from its inward side out to the edge.
                double s=Math.Max(0,Math.Min(1,Blend));s=s*s*(3-2*s);
                Orange(g,WipedBlock(GrowBlock(W,H),growSide,s,GrowFadeWidth(W,H)),growSide,GrowFadeWidth(W,H));
                return;
            }
            if(growing){
                Point at=GrowImageAt(W,H);
                Part(g,Image,at.X,at.Y,0,0,Image.Width,Image.Height);
                Orange(g,GrowBlock(W,H),growSide,GrowFadeWidth(W,H));
                return;
            }
            // Shrinking (and still pictures): plain crossfade to the new layout.
            DrawSlices(g,W,H);
            if(NewImage!=null&&Blend>0){
                if(Blend>=1.0){Part(g,NewImage,0,0,0,0,NewImage.Width,NewImage.Height);return;}
                using(var attrs=new System.Drawing.Imaging.ImageAttributes()){
                    var matrix=new System.Drawing.Imaging.ColorMatrix();matrix.Matrix33=(float)Blend;
                    attrs.SetColorMatrix(matrix);
                    g.DrawImage(NewImage,new Rectangle(0,0,NewImage.Width,NewImage.Height),
                        0,0,NewImage.Width,NewImage.Height,GraphicsUnit.Pixel,attrs);
                }
            }
        }
        // Shrinking reveal (the cover is still at the old frame): the orange
        // retreats from the old outer edge in to the new edge, the fade then
        // pulls into that edge, and only the final area keeps a picture
        // (old blending into new); everything beyond becomes empty as the
        // orange passes, so the window visibly shrinks into place.
        private static void DrawFaded(Graphics g,Bitmap img,Point at,double alpha){
            if(alpha<=0||OrangeOnly)return;
            if(alpha>=1.0){Part(g,img,at.X,at.Y,0,0,img.Width,img.Height);return;}
            using(var attrs=new System.Drawing.Imaging.ImageAttributes()){
                var matrix=new System.Drawing.Imaging.ColorMatrix();matrix.Matrix33=(float)alpha;attrs.SetColorMatrix(matrix);
                g.DrawImage(img,new Rectangle(at.X,at.Y,img.Width,img.Height),0,0,img.Width,img.Height,GraphicsUnit.Pixel,attrs);
            }
        }
        // Only the orange is drawn (the real windows show through): the
        // wipe after a release, once they have redrawn underneath.
        public static bool OrangeOnly;
        private static void Part(Graphics g,Bitmap img,int dx,int dy,int sx,int sy,int w,int h){
            if(w<=0||h<=0||OrangeOnly)return;
            g.DrawImage(img,new Rectangle(dx,dy,w,h),new Rectangle(sx,sy,w,h),GraphicsUnit.Pixel);
        }
        // Growing: the old picture stays put at real size (pinned to the
        // side that is not moving) and a solid orange block covers the new
        // area, same geometry as the drag preview so release changes nothing.
        private Point GrowImageAt(int W,int H){
            if(Side==WMSZ_LEFT)return new Point(W-Image.Width,0);
            if(Side==WMSZ_TOP)return new Point(0,H-Image.Height);
            return Point.Empty;
        }
        public int Band;
        // Final size along the drag axis. The orange block runs from the
        // smaller of the old/final size out to the current edge: growing it
        // is the new area, shrinking it is the part being cut off (and it
        // collapses as the edge slides in).
        public int TargetSize=-1;
        private bool Horizontal{get{return Side==WMSZ_LEFT||Side==WMSZ_RIGHT||Side==0;}}
        private int OldSize{get{return Horizontal?Image.Width:Image.Height;}}
        private int Final{get{return TargetSize<0?OldSize:TargetSize;}}
        private bool Shrinking{get{return Final<OldSize;}}
        // The orange is solid for at least this far in from the moving edge,
        // more than the frame cap and corner triangle, so a corner is only
        // ever fully hidden or fully shown (never half covered).
        public const int CornerBand=ResizeGripThickness*4+8;
        // Shrink only: 0..1 progress of the final clear (the solid band at
        // the edge wiping outward, as at the end of a grow).
        public double Wipe;
        // The finished window's own bottom corner on the moving side (just its
        // orange pixels: frame bars and chamfer triangle), cut from the new
        // picture. Drawn over the orange once the edge is at its final place:
        // invisible on the solid orange, whole as the orange clears, and
        // identical to what the window shows afterwards (nothing redrawn).
        private Bitmap finalCorner;private Bitmap finalCornerFor;
        private void PaintFinalCorner(Graphics g,int W,int H){
            if(NewImage==null||Reveal<=0)return;
            if((Horizontal?W:H)!=Final)return;
            if(finalCornerFor!=NewImage){
                if(finalCorner!=null)finalCorner.Dispose();
                finalCornerFor=NewImage;
                int nw=NewImage.Width,nh=NewImage.Height,s=Math.Min(Math.Min(nw,nh),CornerBand+4);
                finalCorner=new Bitmap(nw,nh,System.Drawing.Imaging.PixelFormat.Format32bppArgb);
                var spots=new List<Point>();
                if(Side==WMSZ_RIGHT||Side==0||Side==WMSZ_BOTTOM)spots.Add(new Point(nw-s,nh-s));
                if(Side==WMSZ_LEFT||Side==WMSZ_BOTTOM)spots.Add(new Point(0,nh-s));
                foreach(Point sp in spots)
                    for(int y=sp.Y;y<sp.Y+s;y++)for(int x=sp.X;x<sp.X+s;x++){
                        Color c=NewImage.GetPixel(x,y);
                        if(Math.Abs(c.R-255)+Math.Abs(c.G-151)+Math.Abs(c.B-43)<60)finalCorner.SetPixel(x,y,Color.FromArgb(255,c));
                    }
            }
            Point at=Side==WMSZ_LEFT?new Point(W-NewImage.Width,0):Side==WMSZ_TOP?new Point(0,H-NewImage.Height):Point.Empty;
            g.DrawImageUnscaled(finalCorner,at.X,at.Y);
        }
        private Rectangle GrowBlock(int W,int H){
            // Shrinking: no solid block; a zero-width anchor at the outer
            // edge so the fade runs clear (new edge) -> solid (old edge).
            if(Shrinking){
                int b=CornerBand;
                if(Side==WMSZ_LEFT)return new Rectangle(0,0,b,H);
                if(Side==WMSZ_TOP)return new Rectangle(0,0,W,b);
                if(Side==WMSZ_BOTTOM)return new Rectangle(0,H-b,W,b);
                return new Rectangle(W-b,0,b,H);
            }
            // Solid from a fixed point CornerBand inside the old edge, so the
            // old corner stays fully covered and nothing moves under the
            // mouse except the outer edge.
            int a=Math.Min(OldSize,Final)-Band-CornerBand;
            if(Side==WMSZ_LEFT)return new Rectangle(0,0,Math.Max(0,W-a),H);
            if(Side==WMSZ_TOP)return new Rectangle(0,0,W,Math.Max(0,H-a));
            if(Side==WMSZ_BOTTOM)return new Rectangle(0,a,W,Math.Max(0,H-a));
            return new Rectangle(a,0,Math.Max(0,W-a),H);
        }
        // The block with its inward side (and the soft fade ahead of it)
        // pushed toward the moving edge by progress 0..1; at 1 it is gone.
        private Rectangle CoveredZone(int W,int H){
            Rectangle b=GrowBlock(W,H);int f=GrowFadeWidth(W,H);
            if(Side==WMSZ_LEFT)return new Rectangle(b.Left,b.Top,b.Width+f,b.Height);
            if(Side==WMSZ_TOP)return new Rectangle(b.Left,b.Top,b.Width,b.Height+f);
            if(Side==WMSZ_BOTTOM)return new Rectangle(b.Left,b.Top-f,b.Width,b.Height+f);
            return new Rectangle(b.Left-f,b.Top,b.Width+f,b.Height);
        }
        // Never wider than 60% of the part of the window that stays, so the
        // fade always ends inside it instead of against the far frame bar.
        private int GrowFadeWidth(int W,int H){
            if(Shrinking)return Math.Max(Math.Max(8,Strip+6),(Horizontal?W:H)-CornerBand-Final);
            // Never narrower than the edge strip (frame bar plus the corner
            // triangle), so a small grow still covers the old corner and it
            // is not seen swapping for the new one.
            int least=Math.Max(8,Strip+6);
            if(FadeAtLeast>0)least=Math.Max(least,Math.Min(FadeAtLeast,Math.Min(OldSize,Final)*3/5));
            return Math.Max(least,Math.Min(Math.Max(least,GrowFadeFor(Math.Abs(Final-OldSize))),Math.Min(OldSize,Final)*3/5));
        }
        private static Rectangle WipedBlock(Rectangle block,int side,double progress,int GrowFade){
            bool horizontal=side==WMSZ_LEFT||side==WMSZ_RIGHT;
            int span=(horizontal?block.Width:block.Height)+GrowFade;
            int shift=(int)Math.Round(span*progress);
            if(side==WMSZ_RIGHT)return new Rectangle(block.Left+shift,block.Top,block.Width-shift+GrowFade,block.Height);
            if(side==WMSZ_BOTTOM)return new Rectangle(block.Left,block.Top+shift,block.Width,block.Height-shift+GrowFade);
            if(side==WMSZ_LEFT)return new Rectangle(block.Left-GrowFade,block.Top,block.Width-shift+GrowFade,block.Height);
            return new Rectangle(block.Left,block.Top-GrowFade,block.Width,block.Height-shift+GrowFade);
        }
        private void DrawSlices(Graphics g,int W,int H){
            int iw=Image.Width,ih=Image.Height;
            if(Side==WMSZ_LEFT||Side==WMSZ_RIGHT){
                bool right=Side==WMSZ_RIGHT;
                int t0=Math.Max(0,Math.Min(ih,TitleTop)),t1=Math.Max(t0,Math.Min(ih,TitleBottom));
                Rows(g,0,t0,Strip,right,iw,W);Rows(g,t0,t1,TitleStrip,right,iw,W);Rows(g,t1,ih,Strip,right,iw,W);
            }else if(Side==WMSZ_TOP||Side==WMSZ_BOTTOM){
                int s=Math.Max(0,Math.Min(Math.Min(ih,H),Strip)),keep=Math.Min(ih-s,H-s);
                if(Side==WMSZ_BOTTOM){Part(g,Image,0,0,0,0,iw,keep);Part(g,Image,0,H-s,0,ih-s,iw,s);}
                else{Part(g,Image,0,H-keep,0,ih-keep,iw,keep);Part(g,Image,0,0,0,0,iw,s);}
            }else Part(g,Image,0,0,0,0,iw,ih);
        }
        private void Rows(Graphics g,int y0,int y1,int strip,bool right,int iw,int W){
            int h=y1-y0;if(h<=0)return;
            int s=Math.Max(0,Math.Min(Math.Min(iw,W),strip)),keep=Math.Min(iw-s,W-s);
            if(right){Part(g,Image,0,y0,0,y0,keep,h);Part(g,Image,W-s,y0,iw-s,y0,s,h);}
            else{Part(g,Image,W-keep,y0,iw-keep,y0,keep,h);Part(g,Image,0,y0,0,y0,s,h);}
        }
        public void Dispose(){if(Image!=null)Image.Dispose();if(NewImage!=null)NewImage.Dispose();Image=NewImage=null;if(finalCorner!=null)finalCorner.Dispose();finalCorner=null;finalCornerFor=null;
            if(smearContent!=null)smearContent.Dispose();if(smearSmall!=null)smearSmall.Dispose();smearContent=smearSmall=null;}
    }
    // One overlay plus its picture, drawn at a given screen rectangle inside
    // a fixed canvas (so the layered window itself never has to grow).
    private sealed class ResizeLayer {
        public ForgeWindow Owner;public LayeredOverlay Window=new LayeredOverlay();
        public ResizeFrame Frame=new ResizeFrame();public Rectangle Canvas;
        // Where the window was before the reflow and where it ended up.
        public Rectangle OldBounds,NewBounds;
        // Group member: 0 = same size (unchanged or only moved), 1 = grows,
        // 2 = shrinks.
        public int Kind;
        // Drag-preview neighbour picture taken over by the release: where its
        // real window was before the gesture.
        public bool Reused;public Rectangle StartBounds;
        // Full picture from before the gesture, and how much of its left side
        // the current Frame.Image leaves out (pushed along: hidden under the
        // growing window's orange).
        public Bitmap Original;public int CroppedBy;
        // Pushed right (left and right edges both moved right): the part still
        // visible grows on its right side like a growing window.
        public readonly List<Rectangle> BackUnder=new List<Rectangle>();
        // Release of a pushed window: how far its content was shifted in the
        // preview; the shift slides back to 0 (no crossfade of two offset
        // pictures, which doubled the buttons).
        public int PushDx;
        // Side the window is pushed toward (its leading edge): that side
        // shows orange, the opposite side is cut off by the same amount.
        public int PushSide=WMSZ_RIGHT;
        // Moving down: besides the orange over the new space below, the strip
        // it leaves above gets a block like the toolbar's shrink band beside
        // it (solid, fading into the window), which shrinks away with the
        // slide on release.
        public bool PushTrail;
        // How far it was carried (the trailing block's length): can be more
        // than its own size, unlike the picture's crop.
        public int TrailBy;
        // Moving up: the whole picture, uncut, from its new top down to where
        // its bottom was (orange over the new space on top, like the
        // toolbar's own grow beside it); on release the bottom edge and the
        // content slide up together.
        public bool PushExtend;
        // Orange over one edge (its bar and corner triangle), solid at the
        // edge and fading inward, at EdgeCoverAlpha: the edge comes into view
        // softly instead of as a sharp line and triangle.
        public int EdgeCoverSide,EdgeCoverWidth;public float EdgeCoverAlpha;
        // Growing to the left into a shrinking window's space (right edge
        // held): the mirror of moving up. Its old picture sits at the right
        // with orange over the new space; on release the picture slides left
        // as the orange shrinks, the new layout coming in behind it.
        public bool PushSlide;
        // Pushed against the screen edge and made narrower (right edge held).
        public bool Squeezed;
        public Rectangle PushRect(Rectangle at){
            if(PushSlide&&Original!=null)return new Rectangle(at.X,at.Y,Math.Min(at.Width,Original.Width+Math.Max(0,CroppedBy)),at.Height);
            if(!PushExtend||CroppedBy<=0)return at;
            return new Rectangle(at.X,at.Y,at.Width,at.Height+CroppedBy);
        }
        public void SetPushCrop(ForgeWindow owner,Rectangle at,int crop){
            if(Original==null)return;
            if(PushSlide){
                crop=Math.Max(0,crop);
                if(Frame.Image!=Original){if(Frame.Image!=null)Frame.Image.Dispose();Frame.Image=Original;}
                CroppedBy=crop;
                Kind=1;owner.ConfigureSlices(Frame,WMSZ_LEFT);Frame.Band=0;
                Frame.Reveal=1;Frame.Wipe=0;Frame.TargetSize=Original.Width+crop;
                Frame.FadeAtLeast=GrowFade;
                return;
            }
            if(PushExtend){
                crop=Math.Max(0,crop);
                if(Frame.Image!=Original){if(Frame.Image!=null)Frame.Image.Dispose();Frame.Image=Original;}
                CroppedBy=crop;
                Kind=1;owner.ConfigureSlices(Frame,WMSZ_TOP);Frame.Band=0;
                Frame.Reveal=1;Frame.Wipe=0;Frame.TargetSize=at.Height+crop;
                return;
            }
            bool horizontal=PushSide==WMSZ_LEFT||PushSide==WMSZ_RIGHT;
            TrailBy=PushTrail?Math.Max(0,crop):0;
            crop=Math.Max(0,Math.Min((horizontal?Original.Width:Original.Height)-1,crop));
            if(CroppedBy!=crop||Frame.Image==null){
                Rectangle keep;
                int W=Original.Width,H=Original.Height;
                if(PushSide==WMSZ_RIGHT)keep=new Rectangle(crop,0,W-crop,H);
                else if(PushSide==WMSZ_LEFT)keep=new Rectangle(0,0,W-crop,H);
                else if(PushSide==WMSZ_BOTTOM)keep=new Rectangle(0,crop,W,H-crop);
                else keep=new Rectangle(0,0,W,H-crop);
                Bitmap next=crop==0?Original:Original.Clone(keep,Original.PixelFormat);
                if(Frame.Image!=null&&Frame.Image!=Original)Frame.Image.Dispose();
                Frame.Image=next;CroppedBy=crop;
            }
            Kind=1;owner.ConfigureSlices(Frame,PushSide);Frame.Band=0;
            Frame.Reveal=1;Frame.Wipe=0;Frame.TargetSize=AxisSize(at,PushSide);
        }
        public bool ShowPushed(ForgeWindow owner,Rectangle at){
            Rectangle o=StartBounds;int side=0,d=0;bool trail=false,extend=false,slide=false;
            // Pushed along, or pushed against the screen edge and squeezed
            // (right edge held): either way the left side is cropped under
            // the pusher's orange, so preview and release look the same.
            if(at.Left>o.Left&&at.Right>=o.Right&&at.Left<o.Right){side=WMSZ_RIGHT;d=at.Left-o.Left;}
            // Carried along without resizing (e.g. stacked beside a toolbar
            // whose top edge moved): the same, toward wherever it went.
            else if(at.Size==o.Size&&at!=o){
                // Carried further than its own size too: the trailing block
                // still covers where it was (else it showed twice).
                if(at.Top==o.Top&&at.Left<o.Left){side=WMSZ_LEFT;d=o.Left-at.Left;trail=true;}
                else if(at.Left==o.Left&&at.Top>o.Top){side=WMSZ_BOTTOM;d=at.Top-o.Top;trail=true;}
                else if(at.Left==o.Left&&at.Top<o.Top){side=WMSZ_TOP;d=o.Top-at.Top;extend=true;}
            }
            Squeezed=side==WMSZ_RIGHT&&at.Right==o.Right;
            if(side==0&&at.Right==o.Right&&at.Left<o.Left&&at.Top==o.Top&&at.Height==o.Height){side=WMSZ_LEFT;d=o.Left-at.Left;slide=true;}
            if(side==0)return false;
            if(Original==null)Original=Frame.Image;
            if(!slide)Frame.FadeAtLeast=0;
            if(PushSide!=side||PushTrail!=trail||PushExtend!=extend||PushSlide!=slide){PushSide=side;PushTrail=trail;PushExtend=extend;PushSlide=slide;CroppedBy=-1;}
            SetPushCrop(owner,at,d);
            return true;
        }
        public Rectangle LastAt{get{return lastAt;}}
        private Bitmap buffer,sample;
        private Rectangle lastAt=Rectangle.Empty;private double lastBlend;
        // Motion blur: the frame is drawn at several positions between where
        // it was last shown and where it is now, averaged. Whatever moved (the
        // sliding edge, its bars and corner, the orange) smears along its path;
        // anything that stayed put is identical in every pass and stays sharp.
        public void DrawMotion(Rectangle at){
            if(Frame.Delta){Draw(at);return;}
            Rectangle from=lastAt;
            double blendTo=Frame.Blend,blendFrom=from.IsEmpty?blendTo:lastBlend;
            int travel=from.IsEmpty?0:Math.Max(Math.Max(Math.Abs(at.Left-from.Left),Math.Abs(at.Right-from.Right)),
                Math.Max(Math.Abs(at.Top-from.Top),Math.Abs(at.Bottom-from.Bottom)));
            // The orange wipe moves across the window as Blend advances.
            int axis=Frame.Side==WMSZ_TOP||Frame.Side==WMSZ_BOTTOM?at.Height:at.Width;
            travel=Math.Max(travel,(int)Math.Round(Math.Abs(blendTo-blendFrom)*axis));
            if(travel<3){Draw(at);return;}
            if(at==from&&Frame.CanWipeMotion){
                EnsureBuffer();
                int samples=Math.Max(4,Math.Min(16,travel/2));
                var swwm=System.Diagnostics.Stopwatch.StartNew();
                using(Graphics g=Graphics.FromImage(buffer)){
                    g.CompositingMode=System.Drawing.Drawing2D.CompositingMode.SourceCopy;g.Clear(Color.Transparent);
                    g.CompositingMode=System.Drawing.Drawing2D.CompositingMode.SourceOver;
                    g.TranslateTransform(at.X-Canvas.X,at.Y-Canvas.Y);
                    g.SetClip(new Rectangle(0,0,at.Width,at.Height));
                    Frame.RenderWipeMotion(g,at.Width,at.Height,blendFrom,blendTo,samples);
                }
                ResizeFrame.ProfileWipe+=swwm.Elapsed.TotalMilliseconds;
                lastAt=at;lastBlend=blendTo;
                Show();
                return;
            }
            // The picture is already smeared along the axis: extra passes would
            // only cost frame time.
            if(Frame.Smear>0.02f){Draw(at);return;}
            int n=2;
            var swm=System.Diagnostics.Stopwatch.StartNew();ResizeFrame.ProfileSamples+=n;
            EnsureBuffer();
            if(sample==null||sample.Width!=buffer.Width||sample.Height!=buffer.Height){
                if(sample!=null)sample.Dispose();
                sample=new Bitmap(buffer.Width,buffer.Height,System.Drawing.Imaging.PixelFormat.Format32bppPArgb);
            }
            using(Graphics acc=Graphics.FromImage(buffer))
            using(var attrs=new System.Drawing.Imaging.ImageAttributes()){
                acc.CompositingMode=System.Drawing.Drawing2D.CompositingMode.SourceCopy;
                acc.Clear(Color.Transparent);
                acc.CompositingMode=System.Drawing.Drawing2D.CompositingMode.SourceOver;
                for(int i=0;i<n;i++){
                    double k=(i+1)/(double)n;
                    Frame.Blend=blendFrom+(blendTo-blendFrom)*k;
                    Rectangle r=new Rectangle(Mix(from.X,at.X,k),Mix(from.Y,at.Y,k),Mix(from.Width,at.Width,k),Mix(from.Height,at.Height,k));
                    RenderInto(sample,r);
                    // Running average: sample i is weighted 1/(i+1).
                    var matrix=new System.Drawing.Imaging.ColorMatrix();matrix.Matrix33=1f/(i+1);
                    attrs.SetColorMatrix(matrix);
                    acc.DrawImage(sample,new Rectangle(0,0,sample.Width,sample.Height),0,0,sample.Width,sample.Height,GraphicsUnit.Pixel,attrs);
                }
            }
            Frame.Blend=blendTo;
            lastAt=at;lastBlend=blendTo;
            ResizeFrame.ProfileMotion+=swm.Elapsed.TotalMilliseconds;
            Show();
        }
        private static int Mix(int a,int b,double k){return (int)Math.Round(a+(b-a)*k);}
        private void EnsureBuffer(){
            if(buffer==null||buffer.Width!=Canvas.Width||buffer.Height!=Canvas.Height){
                if(buffer!=null)buffer.Dispose();
                buffer=new Bitmap(Math.Max(1,Canvas.Width),Math.Max(1,Canvas.Height),System.Drawing.Imaging.PixelFormat.Format32bppPArgb);
            }
        }
        private void RenderInto(Bitmap target,Rectangle at){
            using(Graphics g=Graphics.FromImage(target)){
                g.CompositingMode=System.Drawing.Drawing2D.CompositingMode.SourceCopy;
                g.Clear(Color.Transparent);
                g.CompositingMode=System.Drawing.Drawing2D.CompositingMode.SourceOver;
                g.TranslateTransform(at.X-Canvas.X,at.Y-Canvas.Y);
                g.SetClip(new Rectangle(0,0,at.Width,at.Height));
                Frame.RenderBlurred(g,at.Width,at.Height);
            }
        }
        // Drag preview of a grow: the last `tail` pixels at the moving edge
        // fade from solid to clear toward the edge (where the edge has been
        // during this frame), i.e. a motion-blurred edge.
        // Screen areas of other windows this cover runs over (grow preview).
        // The cover stays solid over them; past its moving edge an orange
        // fade runs on into them (the canvas is that much larger).
        public readonly List<Rectangle> FadeInto=new List<Rectangle>();
        public int FadeSide;public float FadeAmount=1f;
        public const int FadeOut=64;
        // How far the fade runs out past the edge (set per gesture: as far
        // as the orange fades inward, so the bar is even on both sides).
        public int FadeOutWidth=FadeOut;
        private void ApplyFade(){
            if(FadeInto.Count==0||buffer==null||lastAt.IsEmpty)return;
            Rectangle at=new Rectangle(lastAt.X-Canvas.X,lastAt.Y-Canvas.Y,lastAt.Width,lastAt.Height);
            Rectangle strip;System.Drawing.Drawing2D.LinearGradientMode mode;bool solidFirst;
            if(FadeSide==WMSZ_LEFT){strip=new Rectangle(at.Left-FadeOutWidth,at.Top,FadeOutWidth,at.Height);mode=System.Drawing.Drawing2D.LinearGradientMode.Horizontal;solidFirst=false;}
            else if(FadeSide==WMSZ_TOP){strip=new Rectangle(at.Left,at.Top-FadeOutWidth,at.Width,FadeOutWidth);mode=System.Drawing.Drawing2D.LinearGradientMode.Vertical;solidFirst=false;}
            else if(FadeSide==WMSZ_BOTTOM){strip=new Rectangle(at.Left,at.Bottom,at.Width,FadeOutWidth);mode=System.Drawing.Drawing2D.LinearGradientMode.Vertical;solidFirst=true;}
            else{strip=new Rectangle(at.Right,at.Top,FadeOutWidth,at.Height);mode=System.Drawing.Drawing2D.LinearGradientMode.Horizontal;solidFirst=true;}
            strip.Intersect(new Rectangle(0,0,buffer.Width,buffer.Height));
            if(strip.Width<=0||strip.Height<=0)return;
            if(FadeAmount<=0.01f)return;
            Color solid=Color.FromArgb((int)(255*Math.Min(1f,FadeAmount)),255,151,43),clear=Color.FromArgb(0,255,151,43);
            using(Graphics g=Graphics.FromImage(buffer))
            using(var brush=new System.Drawing.Drawing2D.LinearGradientBrush(Rectangle.Inflate(strip,1,1),solidFirst?solid:clear,solidFirst?clear:solid,mode)){
                var blend=new System.Drawing.Drawing2D.Blend(9);
                for(int i=0;i<9;i++){double v=i/8.0;blend.Positions[i]=(float)v;double s=v*v*(3-2*v);blend.Factors[i]=(float)s;}
                brush.Blend=blend;
                g.CompositingMode=System.Drawing.Drawing2D.CompositingMode.SourceOver;
                // Only over the neighbours (not out over the desktop).
                using(var only=new Region(Rectangle.Empty)){
                    foreach(Rectangle r in FadeInto)only.Union(new Rectangle(r.X-Canvas.X,r.Y-Canvas.Y,r.Width,r.Height));
                    g.Clip=only;
                }
                g.FillRectangle(brush,strip);
            }
        }
        private static double Smooth(double v){v=Math.Max(0,Math.Min(1,v));return v*v*(3-2*v);}
        public void DrawTail(Rectangle at,int side,int tail){
            if(Frame.Delta){Draw(at);return;}
            Render(at);
            if(tail<2){Show();return;}
            using(Graphics g=Graphics.FromImage(buffer)){
                g.TranslateTransform(at.X-Canvas.X,at.Y-Canvas.Y);
                g.CompositingMode=System.Drawing.Drawing2D.CompositingMode.SourceCopy;
                Rectangle r;System.Drawing.Drawing2D.LinearGradientMode mode;bool solidFirst;
                if(side==WMSZ_LEFT){r=new Rectangle(0,0,tail,at.Height);mode=System.Drawing.Drawing2D.LinearGradientMode.Horizontal;solidFirst=false;}
                else if(side==WMSZ_TOP){r=new Rectangle(0,0,at.Width,tail);mode=System.Drawing.Drawing2D.LinearGradientMode.Vertical;solidFirst=false;}
                else if(side==WMSZ_BOTTOM){r=new Rectangle(0,at.Height-tail,at.Width,tail);mode=System.Drawing.Drawing2D.LinearGradientMode.Vertical;solidFirst=true;}
                else{r=new Rectangle(at.Width-tail,0,tail,at.Height);mode=System.Drawing.Drawing2D.LinearGradientMode.Horizontal;solidFirst=true;}
                Color solid=Color.FromArgb(255,255,151,43),clear=Color.FromArgb(0,255,151,43);
                using(var brush=new System.Drawing.Drawing2D.LinearGradientBrush(Rectangle.Inflate(r,1,1),solidFirst?solid:clear,solidFirst?clear:solid,mode)){
                    // Over another window (which has not moved yet) the tail
                    // fades into the window background, never into the
                    // real window behind (it flashed through while moving).
                    var under=new List<Rectangle>();
                    foreach(Rectangle b in BackUnder){
                        Rectangle part=Rectangle.Intersect(new Rectangle(b.X-at.X,b.Y-at.Y,b.Width,b.Height),r);
                        if(!part.IsEmpty)under.Add(part);
                    }
                    var saved=g.Clip;
                    foreach(Rectangle part in under)g.ExcludeClip(part);
                    g.FillRectangle(brush,r);
                    g.Clip=saved;
                    if(under.Count>0)
                        using(SolidBrush back=new SolidBrush(Color.FromArgb(17,18,26)))
                            foreach(Rectangle part in under){
                                g.CompositingMode=System.Drawing.Drawing2D.CompositingMode.SourceCopy;
                                g.FillRectangle(back,part);
                                g.CompositingMode=System.Drawing.Drawing2D.CompositingMode.SourceOver;
                                g.SetClip(part);g.FillRectangle(brush,r);g.Clip=saved;
                            }
                }
            }
            Show();
        }
        // 0..1: solid orange laid over the whole window (snapped grow: the
        // orange covers everything while windows move).
        public float OrangeCover;
        // Screen area this layer never paints (left transparent): a growing
        // window's orange. A snapped neighbour sliding out from under it can
        // then never show on top of it, whatever the window order is.
        public Rectangle ClipOut=Rectangle.Empty;
        private void Show(){
            var sws=System.Diagnostics.Stopwatch.StartNew();
            try{ShowCore();}finally{ResizeFrame.ProfileShow+=sws.Elapsed.TotalMilliseconds;}
        }
        private void ShowCore(){
            ApplyFade();
            if(!ResizeFrame.OrangeOnly&&PushSlide&&Frame.NewImage!=null&&buffer!=null&&!lastAt.IsEmpty&&Frame.NewImage.Width>lastAt.Width){
                // Behind the sliding picture: the new layout's right part,
                // starting just inside the picture's own right edge so that
                // edge (bar and corner) never slides across the window: the
                // window's right side stays where it is.
                int strip=Owner!=null&&!Owner.IsDisposed?Owner.EdgeBand(WMSZ_RIGHT):24;
                int gx=Math.Max(0,lastAt.Width-strip),gw=Frame.NewImage.Width-gx,gh=Math.Min(lastAt.Height,Frame.NewImage.Height);
                using(Graphics g=Graphics.FromImage(buffer)){
                    g.CompositingMode=System.Drawing.Drawing2D.CompositingMode.SourceCopy;
                    g.DrawImage(Frame.NewImage,new Rectangle(lastAt.X+gx-Canvas.X,lastAt.Y-Canvas.Y,gw,gh),new Rectangle(gx,0,gw,gh),GraphicsUnit.Pixel);
                }
            }
            if(EdgeCoverSide!=0&&EdgeCoverAlpha>0.01f&&EdgeCoverWidth>0&&buffer!=null&&!lastAt.IsEmpty){
                Rectangle a=new Rectangle(lastAt.X-Canvas.X,lastAt.Y-Canvas.Y,lastAt.Width,lastAt.Height);
                int w=Math.Min(EdgeCoverWidth,EdgeCoverSide==WMSZ_LEFT||EdgeCoverSide==WMSZ_RIGHT?a.Width:a.Height);
                Rectangle r;System.Drawing.Drawing2D.LinearGradientMode mode;bool solidFirst;
                if(EdgeCoverSide==WMSZ_LEFT){r=new Rectangle(a.X,a.Y,w,a.Height);mode=System.Drawing.Drawing2D.LinearGradientMode.Horizontal;solidFirst=true;}
                else if(EdgeCoverSide==WMSZ_RIGHT){r=new Rectangle(a.Right-w,a.Y,w,a.Height);mode=System.Drawing.Drawing2D.LinearGradientMode.Horizontal;solidFirst=false;}
                else if(EdgeCoverSide==WMSZ_TOP){r=new Rectangle(a.X,a.Y,a.Width,w);mode=System.Drawing.Drawing2D.LinearGradientMode.Vertical;solidFirst=true;}
                else{r=new Rectangle(a.X,a.Bottom-w,a.Width,w);mode=System.Drawing.Drawing2D.LinearGradientMode.Vertical;solidFirst=false;}
                int al=(int)(255*Math.Min(1f,EdgeCoverAlpha));
                Color solid=Color.FromArgb(al,255,151,43),clear=Color.FromArgb(0,255,151,43);
                using(Graphics g=Graphics.FromImage(buffer))
                using(var brush=new System.Drawing.Drawing2D.LinearGradientBrush(Rectangle.Inflate(r,1,1),solidFirst?solid:clear,solidFirst?clear:solid,mode)){
                    // Solid over the bar and triangle, then a soft fade.
                    var bl=new System.Drawing.Drawing2D.Blend(4);
                    bl.Positions[0]=0f;bl.Positions[1]=0.55f;bl.Positions[2]=0.8f;bl.Positions[3]=1f;
                    if(solidFirst){bl.Factors[0]=0f;bl.Factors[1]=0f;bl.Factors[2]=0.6f;bl.Factors[3]=1f;}
                    else{bl.Factors[0]=0f;bl.Factors[1]=0.4f;bl.Factors[2]=1f;bl.Factors[3]=1f;bl.Positions[1]=0.2f;bl.Positions[2]=0.45f;}
                    brush.Blend=bl;
                    g.CompositingMode=System.Drawing.Drawing2D.CompositingMode.SourceOver;
                    g.FillRectangle(brush,r);
                }
            }
            if(PushTrail&&CroppedBy>0&&buffer!=null&&!lastAt.IsEmpty){
                // The strip it leaves: on the side away from where it moves.
                Rectangle a=new Rectangle(lastAt.X-Canvas.X,lastAt.Y-Canvas.Y,lastAt.Width,lastAt.Height);
                int c=Math.Max(CroppedBy,TrailBy);Rectangle block;
                if(PushSide==WMSZ_BOTTOM)block=new Rectangle(a.X,a.Y-c,a.Width,c);
                else if(PushSide==WMSZ_TOP)block=new Rectangle(a.X,a.Bottom,a.Width,c);
                else if(PushSide==WMSZ_LEFT)block=new Rectangle(a.Right,a.Y,c,a.Height);
                else block=new Rectangle(a.X-c,a.Y,c,a.Height);
                Rectangle clipped=Rectangle.Intersect(block,new Rectangle(0,0,buffer.Width,buffer.Height));
                if(clipped.Width>0&&clipped.Height>0)
                    using(Graphics g=Graphics.FromImage(buffer)){
                        g.CompositingMode=System.Drawing.Drawing2D.CompositingMode.SourceCopy;
                        g.SetClip(clipped);
                        // Solid at the far end, fading into the window's
                        // background where it meets the window.
                        bool vertical=PushSide==WMSZ_TOP||PushSide==WMSZ_BOTTOM;
                        // Like the toolbar's shrink band beside it: one fade
                        // over the whole strip, solid at the old edge, clear
                        // at the new one (no dark colour, rows line up).
                        int fade=c;
                        Rectangle solid,f;bool solidFirst;
                        if(PushSide==WMSZ_BOTTOM){solid=new Rectangle(block.X,block.Y,block.Width,c-fade);f=new Rectangle(block.X,block.Bottom-fade,block.Width,fade);solidFirst=true;}
                        else if(PushSide==WMSZ_TOP){f=new Rectangle(block.X,block.Y,block.Width,fade);solid=new Rectangle(block.X,block.Y+fade,block.Width,c-fade);solidFirst=false;}
                        else if(PushSide==WMSZ_LEFT){f=new Rectangle(block.X,block.Y,fade,block.Height);solid=new Rectangle(block.X+fade,block.Y,c-fade,block.Height);solidFirst=false;}
                        else{solid=new Rectangle(block.X,block.Y,c-fade,block.Height);f=new Rectangle(block.Right-fade,block.Y,fade,block.Height);solidFirst=true;}
                        // Under the fade: the part of its picture that was cut
                        // off (the content holds still, so it is exactly what
                        // was there), like the toolbar's band over its own
                        // old picture. Never see-through.
                        if(Original!=null&&!ResizeFrame.OrangeOnly){
                            int ow=Original.Width,oh=Original.Height;
                            Rectangle src;
                            if(PushSide==WMSZ_BOTTOM)src=new Rectangle(0,0,ow,Math.Min(c,oh));
                            else if(PushSide==WMSZ_TOP)src=new Rectangle(0,Math.Max(0,oh-c),ow,Math.Min(c,oh));
                            else if(PushSide==WMSZ_LEFT)src=new Rectangle(Math.Max(0,ow-c),0,Math.Min(c,ow),oh);
                            else src=new Rectangle(0,0,Math.Min(c,ow),oh);
                            g.DrawImage(Original,new Rectangle(block.X,block.Y,src.Width,src.Height),src,GraphicsUnit.Pixel);
                        }
                        Color o=Color.FromArgb(255,255,151,43),back=Color.FromArgb(0,255,151,43);
                        using(var orange=new SolidBrush(o))
                            if(solid.Width>0&&solid.Height>0)g.FillRectangle(orange,solid);
                        if(fade>0)
                            using(var grad=new System.Drawing.Drawing2D.LinearGradientBrush(Rectangle.Inflate(f,vertical?0:1,vertical?1:0),
                                solidFirst?o:back,solidFirst?back:o,vertical?System.Drawing.Drawing2D.LinearGradientMode.Vertical:System.Drawing.Drawing2D.LinearGradientMode.Horizontal)){
                                // Same smooth curve as the band's fade.
                                var bl=new System.Drawing.Drawing2D.Blend(9);
                                for(int i=0;i<9;i++){double t=i/8.0;bl.Positions[i]=(float)t;bl.Factors[i]=(float)(t*t*(3-2*t));}
                                grad.Blend=bl;
                                g.CompositingMode=System.Drawing.Drawing2D.CompositingMode.SourceOver;
                                g.FillRectangle(grad,f);
                            }
                    }
            }
            if(OrangeCover>0.005f&&buffer!=null&&!lastAt.IsEmpty)
                using(Graphics g=Graphics.FromImage(buffer))
                using(var brush=new SolidBrush(Color.FromArgb((int)(255*Math.Min(1f,OrangeCover)),255,151,43)))
                    g.FillRectangle(brush,new Rectangle(lastAt.X-Canvas.X,lastAt.Y-Canvas.Y,lastAt.Width,lastAt.Height));
            if(!ClipOut.IsEmpty&&buffer!=null){
                Rectangle hole=Rectangle.Intersect(ClipOut,Canvas);
                if(hole.Width>0&&hole.Height>0)
                    using(Graphics g=Graphics.FromImage(buffer)){
                        g.CompositingMode=System.Drawing.Drawing2D.CompositingMode.SourceCopy;
                        using(var clear=new SolidBrush(Color.Transparent))
                            g.FillRectangle(clear,new Rectangle(hole.X-Canvas.X,hole.Y-Canvas.Y,hole.Width,hole.Height));
                    }
            }
            // Layers of a group are not shown one by one: their owner draws
            // them all into one overlay per frame (ComposeLayers), so the
            // screen never shows one updated and another not.
            // (Its own overlay is hidden by the owner only after the combined
            // picture is on screen, so there is never a frame with neither.)
            if(Window.ManualOrder)return;
            Window.Present(buffer,Canvas.Location);
        }
        public Bitmap Buffer{get{return buffer;}}
        public void Draw(Rectangle at){Render(at);Show();}
        private void Render(Rectangle at){
            var swr=System.Diagnostics.Stopwatch.StartNew();
            try{RenderCore(at);}finally{ResizeFrame.ProfileLayer+=swr.Elapsed.TotalMilliseconds;}
        }
        public int DrawnTick;public static int Tick;
        private void RenderCore(Rectangle at){
            // Strip layers lay out over their whole canvas: whatever rectangle
            // a caller passes (the drag settle, release setup), never offset.
            if(Frame.Delta)at=Canvas;
            DrawnTick=Tick;
            lastAt=at;lastBlend=Frame.Blend;
            if(buffer==null||buffer.Width!=Canvas.Width||buffer.Height!=Canvas.Height){
                if(buffer!=null)buffer.Dispose();
                buffer=new Bitmap(Math.Max(1,Canvas.Width),Math.Max(1,Canvas.Height),System.Drawing.Imaging.PixelFormat.Format32bppPArgb);
            }
            using(Graphics g=Graphics.FromImage(buffer)){
                g.CompositingMode=System.Drawing.Drawing2D.CompositingMode.SourceCopy;
                g.Clear(Color.Transparent);
                g.CompositingMode=System.Drawing.Drawing2D.CompositingMode.SourceOver;
                // Over other windows the fade runs into the window background
                // (the real windows there have not moved yet and must not
                // show through); elsewhere into nothing.
                if(BackUnder.Count>0&&!ResizeFrame.OrangeOnly)
                    using(SolidBrush back=new SolidBrush(Color.FromArgb(17,18,26)))
                        foreach(Rectangle r in BackUnder){
                            Rectangle part=Rectangle.Intersect(r,at);
                            if(!part.IsEmpty)g.FillRectangle(back,part.X-Canvas.X,part.Y-Canvas.Y,part.Width,part.Height);
                        }
                g.TranslateTransform(at.X-Canvas.X,at.Y-Canvas.Y);
                g.SetClip(new Rectangle(0,0,at.Width,at.Height));
                Frame.RenderBlurred(g,at.Width,at.Height);
            }
        }
        public void Close(){Window.HideOverlay();Window.Dispose();Frame.Dispose();if(buffer!=null)buffer.Dispose();buffer=null;
            if(Original!=null&&Original!=Frame.Image){try{Original.Dispose();}catch{}}Original=null;
            if(sample!=null)sample.Dispose();sample=null;}
    }
    private ResizeLayer resizeLayer;
    // Cover shown while an edge is dragged: a picture of the window taken at
    // the start of the drag, drawn exactly as the release animation draws it.
    private ResizeLayer dragLayer;
    private bool ResizeInProgress{get{return forgeResizeActive||dragLayer!=null||resizeLayer!=null||resizeAnimTimer!=null;}}
    private static int AxisSize(Rectangle r,int edge){return edge==WMSZ_TOP||edge==WMSZ_BOTTOM?r.Height:r.Width;}
    private void ShowDragPreview(Rectangle target)
    {
        if(dragLayer==null){
            Bitmap shot=CaptureSelf();if(shot==null)return;
            dragLayer=new ResizeLayer();dragLayer.Owner=this;dragLayer.Frame.Image=shot;dragLayer.Frame.CornerCut=OuterCornerCut;
            dragLayer.Window.ManualOrder=true;
            ConfigureSlices(dragLayer.Frame,forgeResizeEdge);dragLayer.Frame.Band=0;dragLayer.Frame.Reveal=1;
        }
        Rectangle start=forgeResizeStartBounds;
        bool grow=target.Width>start.Width||target.Height>start.Height;
        if(PictureFreeRelease){
            DrawDelta(dragLayer,start,target,0);
            dragPreviewShown=target;
            ShowPeerPreview(target,grow);
            return;
        }
        dragLayer.Frame.TargetSize=AxisSize(target,forgeResizeEdge);
        dragLayer.Canvas=grow?target:start;
        dragLayer.FadeInto.Clear();
        dragLayer.Frame.SolidShrink=PictureFreeRelease&&!grow&&previewPeerBounds.Count==0;
        dragLayer.Frame.Wipe=0;
        if(!grow){dragLayer.BackUnder.Clear();dragLayer.Draw(start);dragPreviewShown=start;ShowPeerPreview(target,false);return;}
        dragLayer.FadeSide=forgeResizeEdge;
        dragLayer.BackUnder.Clear();
        foreach(ForgeWindow member in SnapGroup(this)){
            if(member==this||member.IsDisposed||!member.Visible)continue;
            if(member.Bounds.IntersectsWith(target)){
                // The orange runs on past the edge into the neighbour (where
                // its preview is), as far as it fades inward: an even bar the
                // neighbour redraws behind on release.
                Rectangle shown;
                dragLayer.FadeInto.Add(previewPeerBounds.TryGetValue(member,out shown)?shown:member.Bounds);
                dragLayer.BackUnder.Add(Rectangle.Intersect(member.Bounds,target));
            }
        }
        dragLayer.FadeOutWidth=Math.Min(160,GrowFadeFor(AxisSize(target,forgeResizeEdge)-AxisSize(start,forgeResizeEdge)));
        if(dragLayer.FadeInto.Count>0)dragLayer.Canvas=ExtendEdge(target,forgeResizeEdge,dragLayer.FadeOutWidth);
        // The orange runs over snapped neighbours too (they move on release):
        // keep the preview above every window of the group.
        if(dragPreviewShown.IsEmpty||!dragPreviewRaised){dragLayer.Window.Raise();dragPreviewRaised=true;}
        // Motion blur on the moving edge: a tail as long as the edge moved
        // since the last frame (only while it moves outward), then a sharp
        // redraw shortly after the mouse stops.
        int moved=dragPreviewShown.IsEmpty?0:AxisSize(target,forgeResizeEdge)-AxisSize(dragPreviewShown,forgeResizeEdge);
        int tail=Math.Max(0,Math.Min(moved,Math.Max(0,AxisSize(target,forgeResizeEdge)-AxisSize(start,forgeResizeEdge))));
        // Over a neighbour the edge already fades out past itself.
        if(dragLayer.FadeInto.Count>0)tail=0;
        dragLayer.DrawTail(target,forgeResizeEdge,Math.Min(tail,160));
        dragPreviewShown=target;
        ShowPeerPreview(target,true);
    }
    // Sharp redraw of the drag preview (and its neighbours) shortly after
    // the mouse stops, so the motion tails go away.
    private void RestartDragSettle()
    {
        if(dragSettleTimer==null){
            dragSettleTimer=new System.Windows.Forms.Timer();dragSettleTimer.Interval=45;
            dragSettleTimer.Tick+=(s,a)=>{
                dragSettleTimer.Stop();
                if(!forgeResizeActive)return;
                Rectangle st=forgeResizeStartBounds;
                bool growing=!dragPreviewShown.IsEmpty&&(dragPreviewShown.Width>st.Width||dragPreviewShown.Height>st.Height);
                Action drawSelf=()=>{
                    if(dragLayer!=null&&!dragPreviewShown.IsEmpty&&dragLayer.Canvas.Contains(dragPreviewShown))
                        dragLayer.Draw(dragPreviewShown);
                };
                // Every draw puts that layer on top: growing, the neighbours
                // first and this window's orange (with its fade) last;
                // shrinking, the other way round.
                foreach(ResizeLayer peerLayer in dragPeerLayers.Values)
                    if(!peerLayer.LastAt.IsEmpty)peerLayer.Draw(peerLayer.LastAt);
                drawSelf();
                OrderDragLayers(growing);
            };
        }
        dragSettleTimer.Stop();dragSettleTimer.Start();
    }
    private Rectangle dragPreviewShown=Rectangle.Empty;
    private System.Windows.Forms.Timer dragSettleTimer;
    private bool dragPreviewRaised;
    private static Rectangle ExtendEdge(Rectangle r,int edge,int by){
        if(edge==WMSZ_LEFT)return new Rectangle(r.X-by,r.Y,r.Width+by,r.Height);
        if(edge==WMSZ_TOP)return new Rectangle(r.X,r.Y-by,r.Width,r.Height+by);
        if(edge==WMSZ_BOTTOM)return new Rectangle(r.X,r.Y,r.Width,r.Height+by);
        return new Rectangle(r.X,r.Y,r.Width+by,r.Height);
    }
    // Pictures of the snapped neighbours during the drag: each follows the
    // edge exactly as its real window will (growing rims get the orange,
    // shrinking ones crop), with motion blur, while the real windows stay
    // still. The release animation takes them over.
    private readonly Dictionary<ForgeWindow,ResizeLayer> dragPeerLayers=new Dictionary<ForgeWindow,ResizeLayer>();
    // A neighbour that touched the dragged edge keeps touching it in the
    // preview: its near edge follows the edge actually shown (the peer was
    // worked out from an earlier step of the constraints and could lag).
    private void AlignPeersToEdge(Rectangle target)
    {
        Rectangle st=forgeResizeStartBounds;const int Touch=12;
        foreach(ForgeWindow peer in previewPeerBounds.Keys.ToList()){
            Rectangle o=peer.Bounds,at=previewPeerBounds[peer];
            if(forgeResizeEdge==WMSZ_RIGHT&&Math.Abs(o.Left-st.Right)<=Touch){
                int left=target.Right+(o.Left-st.Right);
                // Pushed (same width): slide; otherwise move only the near edge.
                at=at.Width==o.Width?new Rectangle(left,at.Top,at.Width,at.Height):Rectangle.FromLTRB(left,at.Top,Math.Max(left+1,at.Right),at.Bottom);
            }else if(forgeResizeEdge==WMSZ_LEFT&&Math.Abs(st.Left-o.Right)<=Touch){
                int right=target.Left-(st.Left-o.Right);at=Rectangle.FromLTRB(Math.Min(at.Left,right-1),at.Top,right,at.Bottom);
            }else if(forgeResizeEdge==WMSZ_BOTTOM&&Math.Abs(o.Top-st.Bottom)<=Touch){
                int top=target.Bottom+(o.Top-st.Bottom);at=Rectangle.FromLTRB(at.Left,top,at.Right,Math.Max(top+1,at.Bottom));
            }else if(forgeResizeEdge==WMSZ_TOP&&Math.Abs(st.Top-o.Bottom)<=Touch){
                int bottom=target.Top-(st.Top-o.Bottom);at=Rectangle.FromLTRB(at.Left,Math.Min(at.Top,bottom-1),at.Right,bottom);
            }else continue;
            if(at!=previewPeerBounds[peer])Trace("Forge peer aligned "+previewPeerBounds[peer]+" -> "+at);
            previewPeerBounds[peer]=at;
        }
    }
    // A layer drawn as its old picture plus orange strips (see Delta).
    private static void DrawDelta(ResizeLayer L,Rectangle oldR,Rectangle newR,double wipe)
    {
        Rectangle canvas=Rectangle.Union(oldR,newR);
        L.Canvas=canvas;ResizeFrame fr=L.Frame;
        fr.Delta=true;fr.DeltaPicture=L.Original??fr.Image;fr.DeltaPictureOld=L.Original!=null;
        fr.DeltaCut=L.Owner!=null&&!L.Owner.IsDisposed?L.Owner.OuterCornerCut:0;
        fr.RimV=fr.RimH=Rectangle.Empty;
        // Only while the strips wipe off the real window (not in the drag
        // preview, which shows the window as it was).
        if(ResizeFrame.OrangeOnly&&L.Owner!=null&&!L.Owner.IsDisposed&&L.Owner.rimBarShown&&L.Owner.WindowState==FormWindowState.Normal){
            Point o=new Point(newR.X-canvas.X,newR.Y-canvas.Y);
            Rectangle v=L.Owner.RimBarRect(true,newR.Size),h=L.Owner.RimBarRect(false,newR.Size);
            if(!v.IsEmpty)v.Offset(o);if(!h.IsEmpty)h.Offset(o);
            fr.RimV=v;fr.RimH=h;fr.RimSpot=L.Owner.rimBarColor;
            fr.RimVOnPage=L.Owner.Padding.Right<=0;fr.RimHOnPage=L.Owner.Padding.Bottom<=0;
        }
        fr.DeltaOld=new Rectangle(oldR.X-canvas.X,oldR.Y-canvas.Y,oldR.Width,oldR.Height);
        fr.DeltaNew=new Rectangle(newR.X-canvas.X,newR.Y-canvas.Y,newR.Width,newR.Height);
        fr.WipePrev=fr.Delta?Math.Min(fr.Wipe,wipe):wipe;
        fr.Wipe=wipe;fr.Smear=0f;fr.Blend=0;fr.NewImage=null;
        L.PushTrail=false;L.PushExtend=false;L.PushSlide=false;L.CroppedBy=0;L.TrailBy=0;
        L.EdgeCoverSide=0;L.FadeInto.Clear();L.BackUnder.Clear();L.ClipOut=Rectangle.Empty;
        L.Draw(canvas);
    }
    private void ShowPeerPreview(Rectangle target,bool grow)
    {
        if(PictureFreeRelease){
            foreach(var entry in previewPeerBounds){
                ForgeWindow peer=entry.Key;
                if(peer==null||peer.IsDisposed||!peer.Visible)continue;
                ResizeLayer layer;
                if(!dragPeerLayers.TryGetValue(peer,out layer)){
                    Bitmap shot=peer.CaptureSelf();if(shot==null)continue;
                    layer=new ResizeLayer();layer.Owner=peer;layer.Frame.Image=shot;layer.Frame.CornerCut=peer.OuterCornerCut;
                    layer.Window.ManualOrder=true;
                    layer.StartBounds=layer.OldBounds=layer.NewBounds=peer.Bounds;layer.Reused=true;
                    dragPeerLayers[peer]=layer;
                }
                layer.NewBounds=entry.Value;
                DrawDelta(layer,layer.StartBounds,entry.Value,0);
            }
            foreach(var entry in dragPeerLayers)
                if(!previewPeerBounds.ContainsKey(entry.Key)&&!entry.Key.IsDisposed){
                    entry.Value.NewBounds=entry.Value.StartBounds;
                    DrawDelta(entry.Value,entry.Value.StartBounds,entry.Value.StartBounds,0);
                }
            RestartDragSettle();
            OrderDragLayers(grow);
            return;
        }
        foreach(var entry in previewPeerBounds){
            ForgeWindow peer=entry.Key;Rectangle at=entry.Value;
            if(peer==null||peer.IsDisposed||!peer.Visible)continue;
            ResizeLayer layer;
            if(!dragPeerLayers.TryGetValue(peer,out layer)){
                Bitmap shot=peer.CaptureSelf();if(shot==null)continue;
                layer=new ResizeLayer();layer.Owner=peer;layer.Frame.Image=shot;layer.Frame.CornerCut=peer.OuterCornerCut;
                layer.Window.ManualOrder=true;
                layer.StartBounds=layer.OldBounds=layer.NewBounds=peer.Bounds;layer.Reused=true;
                dragPeerLayers[peer]=layer;
            }
            Rectangle o=layer.StartBounds;
            bool pushed=layer.ShowPushed(peer,at);
            if(!pushed){
                if(layer.Original!=null&&layer.Frame.Image!=layer.Original){layer.Frame.Image.Dispose();layer.Frame.Image=layer.Original;layer.CroppedBy=0;}
                layer.PushTrail=false;layer.PushExtend=false;layer.PushSlide=false;layer.CroppedBy=0;layer.Frame.FadeAtLeast=0;
                int side=0;
                if(at.Width!=o.Width)side=at.Left!=o.Left?WMSZ_LEFT:WMSZ_RIGHT;
                else if(at.Height!=o.Height)side=at.Top!=o.Top?WMSZ_TOP:WMSZ_BOTTOM;
                layer.Kind=side==0?0:(at.Width>o.Width||at.Height>o.Height)?1:2;
                peer.ConfigureSlices(layer.Frame,side!=0?side:WMSZ_RIGHT);layer.Frame.Band=0;
                layer.Frame.Reveal=1;layer.Frame.Wipe=0;
                layer.Frame.TargetSize=AxisSize(at,side!=0?side:layer.Frame.Side);
            }
            layer.Frame.Blend=0;layer.Frame.Smear=0f;
            layer.Frame.FadedGrow=false;layer.Frame.SeamGlow=false;
            layer.Canvas=Rectangle.Union(layer.Canvas.IsEmpty?o:layer.Canvas,Rectangle.Union(o,at));
            // Never over the dragged window: growing, its orange; shrinking,
            // its old frame with the faded band (the neighbour's new area
            // there showed as a solid block on top of the fade).
            // Shrinking: the dragged window's band (it spans the whole old
            // frame) is the neighbour's growth too, so the neighbour leaves
            // that area empty and the two can never be out of line.
            // Masked under the dragged window: growing, under its orange;
            // shrinking, under its old frame (its band).
            layer.ClipOut=grow?target:forgeResizeStartBounds;
            // Same rule as the dragged window: a window that has to grow shows
            // its new area (orange) during the drag; one that has to shrink
            // keeps its old frame and plays its shrink slide on release.
            // Drawn like the dragged window's own edge: a growing side gets
            // the orange tail while it moves and a sharp edge once it stops;
            // a shrinking one holds its old frame until release.
            // While the dragged window shrinks, it holds its old frame until
            // release; a neighbour growing into that space holds its old
            // frame too, and both edges slide in together on release.
            // Squeezed against the screen edge: a shrink band along its new
            // left edge (the toolbar's orange carried into it, fading in),
            // so the narrowing shows during the drag.
            if(pushed&&layer.Squeezed){
                layer.EdgeCoverSide=WMSZ_LEFT;
                layer.EdgeCoverWidth=Math.Min(320,layer.CroppedBy+peer.EdgeBand(WMSZ_LEFT)+40);
                layer.EdgeCoverAlpha=1f;
            }else layer.EdgeCoverSide=0;
            bool holdOld=layer.Kind==2||(!grow&&layer.Kind==1&&!pushed);
            Rectangle show=holdOld?o:layer.PushRect(at);
            int edgeSide=layer.Frame.Side;
            int moved=layer.LastAt.IsEmpty?0:AxisSize(show,edgeSide)-AxisSize(layer.LastAt,edgeSide);
            layer.DrawTail(show,edgeSide,layer.Kind==1?Math.Max(0,Math.Min(moved,160)):0);
        }
        // Neighbours no longer pushed (the edge went back): back at rest.
        foreach(var entry in dragPeerLayers)
            if(!previewPeerBounds.ContainsKey(entry.Key)&&!entry.Key.IsDisposed){
                ResizeLayer layer=entry.Value;layer.Kind=0;
                if(layer.Original!=null&&layer.Frame.Image!=layer.Original){layer.Frame.Image.Dispose();layer.Frame.Image=layer.Original;layer.CroppedBy=0;}
                layer.PushTrail=false;layer.PushExtend=false;layer.PushSlide=false;layer.CroppedBy=0;layer.Frame.FadeAtLeast=0;
                layer.Frame.TargetSize=AxisSize(layer.StartBounds,layer.Frame.Side);
                layer.ClipOut=grow?target:Rectangle.Empty;layer.Draw(layer.StartBounds);
            }
        RestartDragSettle();
        // Growing: the dragged window's orange stays on top of its neighbours.
        // Shrinking: the neighbours grow over the space it gives up.
        OrderDragLayers(grow);
    }
    // Top first. Only the top one is raised (it is normally already on
    // top, so nothing flips); each other is slotted in right below the one
    // before it.
    private static void OrderLayers(IList<ResizeLayer> topToBottom)
    {
        var list=new List<ResizeLayer>();
        foreach(ResizeLayer layer in topToBottom)
            if(layer!=null){layer.Window.ManualOrder=true;list.Add(layer);}
        // Combined picture first, then the separate overlays go: hiding
        // first left one frame with no cover at all (a flash).
        ComposeLayers(list);
        foreach(ResizeLayer layer in list)layer.Window.HideOverlay();
    }
    // One overlay for the whole group: every layer's last picture, bottom
    // to top, presented in a single atomic update.
    private static LayeredOverlay groupComposite;
    private static Bitmap groupCompositeBitmap;
    private static void ComposeLayers(IList<ResizeLayer> topToBottom)
    {
        Rectangle area=Rectangle.Empty;
        foreach(ResizeLayer layer in topToBottom)
            if(layer.Buffer!=null&&!layer.Canvas.IsEmpty)area=area.IsEmpty?layer.Canvas:Rectangle.Union(area,layer.Canvas);
        if(area.Width<=0||area.Height<=0){HideGroupComposite();return;}
        try{
            if(groupCompositeBitmap==null||groupCompositeBitmap.Width!=area.Width||groupCompositeBitmap.Height!=area.Height){
                if(groupCompositeBitmap!=null)groupCompositeBitmap.Dispose();
                groupCompositeBitmap=new Bitmap(area.Width,area.Height,System.Drawing.Imaging.PixelFormat.Format32bppPArgb);
            }
            using(Graphics g=Graphics.FromImage(groupCompositeBitmap)){
                g.CompositingMode=System.Drawing.Drawing2D.CompositingMode.SourceCopy;
                g.Clear(Color.Transparent);
                g.CompositingMode=System.Drawing.Drawing2D.CompositingMode.SourceOver;
                g.InterpolationMode=System.Drawing.Drawing2D.InterpolationMode.NearestNeighbor;
                for(int i=topToBottom.Count-1;i>=0;i--){
                    ResizeLayer layer=topToBottom[i];Bitmap b=layer.Buffer;
                    if(b==null)continue;
                    g.DrawImageUnscaled(b,layer.Canvas.X-area.X,layer.Canvas.Y-area.Y);
                }
            }
            if(groupComposite==null||groupComposite.IsDisposed)groupComposite=new LayeredOverlay();
            groupComposite.Present(groupCompositeBitmap,area.Location);
        }catch(Exception error){Trace("Group composite unavailable: "+error.Message);}
    }
    private static void HideGroupComposite()
    {
        if(groupComposite!=null&&!groupComposite.IsDisposed){groupComposite.HideOverlay();groupComposite.Alpha=255;}
    }
    private void OrderDragLayers(bool grow)
    {
        var list=new List<ResizeLayer>();
        // The dragged window is always on top: neighbours growing into its
        // space are masked underneath it.
        if(dragLayer!=null)list.Add(dragLayer);
        list.AddRange(dragPeerLayers.Values);
        OrderLayers(list);
    }
    private void CloseDragPreview(){
        foreach(ResizeLayer peerLayer in dragPeerLayers.Values)peerLayer.Close();
        dragPeerLayers.Clear();
        if(dragSettleTimer!=null)dragSettleTimer.Stop();
        dragPreviewRaised=false;
        dragPreviewShown=Rectangle.Empty;
        if(dragLayer!=null){dragLayer.Close();dragLayer=null;}
        if(resizeLayer==null)HideGroupComposite();
    }
    private readonly List<ResizeLayer> resizeGroupLayers=new List<ResizeLayer>();
    private System.Windows.Forms.Timer resizeAnimTimer;
    private Rectangle resizeAnimFrom,resizeAnimTo;
    private DateTime resizeAnimStart;
    private bool resizeApplied;
    private const double ResizeGlideMs=170,ResizeFadeMs=100;
    // Picture of this window as it is now (WebView included), even if covered.
    private Bitmap CaptureSelf()
    {
        Rectangle from=Bounds;Bitmap shot=null;
        try{
            shot=new Bitmap(from.Width,from.Height,System.Drawing.Imaging.PixelFormat.Format32bppRgb);
            bool ok;
            using(Graphics g=Graphics.FromImage(shot)){
                IntPtr dc=g.GetHdc();
                try{ok=PrintWindow(Handle,dc,2);}finally{g.ReleaseHdc(dc);}
            }
            if(!ok)using(Graphics g=Graphics.FromImage(shot))g.CopyFromScreen(from.Location,Point.Empty,from.Size);
            // The rim scrollbars are drawn by the animation at the new size;
            // the picture gets the plain rim where they were.
            foreach(RimBarLayer bar in new RimBarLayer[]{rimBarV,rimBarH})
                if(bar!=null&&!bar.IsDisposed&&bar.Visible)
                    using(Graphics g=Graphics.FromImage(shot))using(var fill=new SolidBrush(bar.OnPage?bar.Spot:Color.FromArgb(255,151,43)))
                        g.FillRectangle(fill,bar.Bounds);
            // The cut-off corner isn't part of the window: make it see-through
            // so pictures of it never show a square corner or junk there.
            int L=OuterCornerCut;
            if(L>0){
                Bitmap cut=new Bitmap(from.Width,from.Height,System.Drawing.Imaging.PixelFormat.Format32bppPArgb);
                using(Graphics g=Graphics.FromImage(cut)){
                    g.DrawImageUnscaled(shot,0,0);
                    g.CompositingMode=System.Drawing.Drawing2D.CompositingMode.SourceCopy;
                    using(var clear=new SolidBrush(Color.Transparent))
                        g.FillPolygon(clear,new Point[]{new Point(0,from.Height-L-1),new Point(0,from.Height),new Point(L+1,from.Height)});
                }
                shot.Dispose();shot=cut;
            }
        }catch(Exception error){Trace("Resize snapshot unavailable: "+error.Message);if(shot!=null)shot.Dispose();shot=null;}
        return shot;
    }
    // Width of a window's own edge band on one side: frame bar plus the
    // bottom corner chamfer.
    private int EdgeBand(int edge)
    {
        int cut=bottomRightCorner!=null?bottomRightCorner.Width:ResizeGripThickness*3;
        if(edge==WMSZ_LEFT)return Padding.Left+cut+2;
        if(edge==WMSZ_RIGHT)return Padding.Right+cut+2;
        if(edge==WMSZ_BOTTOM)return Padding.Bottom+cut+2;
        if(edge==WMSZ_TOP)return Padding.Top+2;
        return 0;
    }
    private void ConfigureSlices(ResizeFrame shot,int edge)
    {
        int cut=bottomRightCorner!=null?bottomRightCorner.Width:ResizeGripThickness*3;
        shot.Side=edge==WMSZ_LEFT||edge==WMSZ_RIGHT||edge==WMSZ_TOP||edge==WMSZ_BOTTOM?edge:0;
        if(edge==WMSZ_LEFT)shot.Strip=Padding.Left+cut+2;
        else if(edge==WMSZ_RIGHT)shot.Strip=Padding.Right+cut+2;
        else if(edge==WMSZ_BOTTOM)shot.Strip=Padding.Bottom+cut+2;
        else if(edge==WMSZ_TOP)shot.Strip=Padding.Top+(forgeTitleBar!=null?forgeTitleBar.Height:38)+2;
        shot.TitleStrip=shot.Strip;
        // Frame bars and the bottom corner triangles: kept out of the smear.
        shot.InsetLeft=Padding.Left;shot.InsetRight=Padding.Right;shot.InsetTop=Padding.Top;
        shot.InsetBottom=Padding.Bottom+cut+4;
        if(forgeTitleBar!=null&&(edge==WMSZ_LEFT||edge==WMSZ_RIGHT)){
            Rectangle bar=forgeTitleBar.RectangleToScreen(forgeTitleBar.ClientRectangle);
            shot.TitleTop=bar.Top-Top;shot.TitleBottom=bar.Bottom-Top;
            int half=Width/2;
            foreach(Control c in forgeTitleBar.Controls){
                if(!c.Visible||c==resizeCover)continue;
                Rectangle r=c.RectangleToScreen(c.ClientRectangle);
                int l=r.Left-Left,rr=r.Right-Left;
                if(edge==WMSZ_RIGHT&&l>half)shot.TitleStrip=Math.Max(shot.TitleStrip,Width-l+4);
                if(edge==WMSZ_LEFT&&rr<half)shot.TitleStrip=Math.Max(shot.TitleStrip,rr+4);
            }
        }
    }
    // ---- Minimize / restore swipe -------------------------------------
    // Windows' own minimize animation showed the WebView redrawing. Forge
    // covers the windows with their picture and swipes it like a resize:
    // minimizing, an orange band wipes down over each window, then wipes
    // away; restoring plays it upward, and the real windows show only once
    // the picture is fully back, so their redraw is never seen.
    private const int SC_MINIMIZE_CMD=0xF020;
    private Bitmap minimizedPicture;private Rectangle minimizedBounds;
    private Rectangle lastNormalBounds=Rectangle.Empty;private bool minimizeAnimated,minimizedFromMaximized;
    private static LayeredOverlay swipeLayer;private static System.Windows.Forms.Timer swipeTimer;
    private sealed class SwipePart{public Rectangle Bounds;public Bitmap Picture;public ForgeWindow Window;}
    // Windows kept off screen (DWM cloak) while a restore swipe covers where
    // they come back; shown again once the orange is fully up.
    private static List<ForgeWindow> swipeCloaked=new List<ForgeWindow>();
    // The page ignores the still pointer until it really moves, so a move,
    // resize or restore never flips hover looks on and off by itself.
    // The title buttons keep their hover look when the window goes away
    // under a still pointer (minimize, restore, maximize): the look was in
    // the minimize picture and came back flickering against the live
    // button. Tell them the mouse left; a real move hovers them again.
    private void ResetChromeHover()
    {
        foreach(Button b in new Button[]{forgeCloseButton,forgeMaximizeButton,forgeMinimizeButton,forgeFloatButton}){
            try{if(b!=null&&!b.IsDisposed&&b.IsHandleCreated){SendIconMessage(b.Handle,0x02A3,IntPtr.Zero,IntPtr.Zero);b.Update();}}catch{}
        }
    }
    private void FreezePageHover()
    {
        try{if(!IsDisposed&&view!=null&&view.CoreWebView2!=null)view.CoreWebView2.ExecuteScriptAsync("window.forgeFreezeHover&&window.forgeFreezeHover()");}catch{}
    }
    private bool firstPaintPending;
    private void RevealFirstPaint()
    {
        if(!firstPaintPending||IsDisposed)return;
        firstPaintPending=false;
        // One more composed frame so the page's picture is surely there.
        BeginInvoke(new Action(delegate{try{DwmFlush();}catch{}SetCloak(this,false);}));
    }
    private sealed class PaintWait{public int Pending;public System.Threading.ManualResetEvent Done=new System.Threading.ManualResetEvent(false);}
    private static PaintWait pagePaintWait;
    private static void AskPagesPainted(List<ForgeWindow> shown,PaintWait wait)
    {
        var pages=shown.Where(w=>!w.IsDisposed&&w.view!=null&&w.view.CoreWebView2!=null).ToList();
        if(pages.Count==0){wait.Done.Set();return;}
        wait.Pending=pages.Count;pagePaintWait=wait;
        foreach(ForgeWindow w in pages){
            try{w.view.CoreWebView2.ExecuteScriptAsync(
                "requestAnimationFrame(()=>requestAnimationFrame(()=>{try{chrome.webview.postMessage('forge-restore-painted')}catch(e){}}))");}
            catch{if(System.Threading.Interlocked.Decrement(ref wait.Pending)<=0)wait.Done.Set();}
        }
    }
    private static void SetCloak(ForgeWindow w,bool on)
    {
        if(on&&w!=null)w.FreezePageHover();
        try{if(w!=null&&!w.IsDisposed&&w.IsHandleCreated){int v=on?1:0;DwmSetWindowAttribute(w.Handle,13,ref v,4);}}catch{}
    }
    private static void UncloakSwipeWindows()
    {
        foreach(ForgeWindow w in swipeCloaked)SetCloak(w,false);
        swipeCloaked.Clear();
    }
    // Swipes play on their own thread: Forge's UI thread is busiest exactly
    // when windows restore, move or redraw, and a timer there stalled the
    // animation mid-way (it jumped to the end).
    private sealed class SwipeRun{public volatile bool Cancel;public System.Threading.Thread Thread;}
    private static SwipeRun swipeRun;
    private static void StopSwipe()
    {
        UncloakSwipeWindows();
        SwipeRun run=swipeRun;swipeRun=null;
        if(run!=null){run.Cancel=true;try{if(run.Thread!=null)run.Thread.Join(120);}catch{}}
        if(swipeTimer!=null){swipeTimer.Stop();swipeTimer.Dispose();swipeTimer=null;}
        if(swipeLayer!=null){try{swipeLayer.HideOverlay();swipeLayer.Dispose();}catch{}swipeLayer=null;}
    }
    private static Bitmap GrabScreen(Rectangle area)
    {
        if(area.Width<=0||area.Height<=0)return null;
        try{
            var bmp=new Bitmap(area.Width,area.Height,System.Drawing.Imaging.PixelFormat.Format32bppPArgb);
            using(Graphics g=Graphics.FromImage(bmp)){
                IntPtr dst=g.GetHdc(),src=GetDC(IntPtr.Zero);
                try{BitBlt(dst,0,0,area.Width,area.Height,src,area.X,area.Y,0x00CC0020|0x40000000);}
                finally{ReleaseDC(IntPtr.Zero,src);g.ReleaseHdc(dst);}
            }
            return bmp;
        }catch{return null;}
    }
    private static void AnimateMinimize(IEnumerable<ForgeWindow> windows)
    {
        foreach(ForgeWindow w in windows.ToList())if(w!=null){w.FreezePageHover();w.ResetChromeHover();}
        try{
            var parts=new List<SwipePart>();var grabs=new List<Bitmap>();
            foreach(ForgeWindow w in windows.ToList()){
                if(w==null||w.IsDisposed||!w.Visible||w.Opacity<=0||w.WindowState==FormWindowState.Minimized)continue;
                Bitmap shot=w.CaptureSelf();if(shot==null)continue;
                if(w.minimizedPicture!=null)w.minimizedPicture.Dispose();
                w.minimizedPicture=shot;w.minimizedBounds=w.WindowState==FormWindowState.Normal?w.Bounds:Rectangle.Empty;
                w.minimizeAnimated=true;
                // The wipe starts from what is on screen, so a window partly
                // under another app does not jump in front first. The full
                // picture is kept for the restore, which raises it.
                Bitmap seen=GrabScreen(w.Bounds);
                if(seen!=null)grabs.Add(seen);
                parts.Add(new SwipePart{Bounds=w.Bounds,Picture=seen??shot});
            }
            // RunSwipe draws from its own copies.
            try{if(parts.Count>0)RunSwipe(parts,false,null);}
            finally{foreach(Bitmap b in grabs)b.Dispose();}
        }catch(Exception error){Trace("Minimize swipe unavailable: "+error.Message);StopSwipe();}
    }
    private static void AnimateRestore(IEnumerable<ForgeWindow> windows)
    {
        try{
            var restoring=new List<ForgeWindow>();
            foreach(ForgeWindow w in windows.ToList()){
                // Forge's hidden host is never shown, so it never comes back.
                if(w==null||w.IsDisposed||w==mainWindow||!w.Visible||w.WindowState!=FormWindowState.Minimized)continue;
                restoring.Add(w);
            }
            if(restoring.Count==0)return;
            // Nothing of them shows until the orange is fully up.
            StopSwipe();
            foreach(ForgeWindow w in restoring){SetCloak(w,true);swipeCloaked.Add(w);}
            ForgeWindow first=restoring[0];
            // After Windows has restored them: play over where they really are.
            first.BeginInvoke(new Action(delegate{
                try{
                    var parts=new List<SwipePart>();
                    foreach(ForgeWindow w in restoring){
                        // Group members Windows has not restored yet come back
                        // now (still hidden), so they play with the rest.
                        if(!w.IsDisposed&&w.WindowState==FormWindowState.Minimized){
                            try{w.WindowState=w.minimizedFromMaximized?FormWindowState.Maximized:FormWindowState.Normal;}catch{}
                        }
                        if(w.IsDisposed||w.WindowState==FormWindowState.Minimized)continue;
                        // Exactly where and how big it was: Windows' restore
                        // came back a frame width bigger each time.
                        if(w.WindowState==FormWindowState.Normal&&!w.minimizedBounds.IsEmpty&&w.Bounds!=w.minimizedBounds){
                            Rectangle b=w.minimizedBounds;w.SetBounds(b.X,b.Y,b.Width,b.Height,BoundsSpecified.All);
                        }
                        Rectangle at=w.Bounds;
                        // The old picture only fits at the same size. Without
                        // one, the orange uncovers the live window instead.
                        Bitmap pic=w.minimizedPicture!=null&&w.minimizedPicture.Size==at.Size?w.minimizedPicture:null;
                        // No saved picture (minimized from outside Forge, or the
                        // size changed): the wipe holds full orange, lets the
                        // page draw underneath, and pictures the live window.
                        parts.Add(new SwipePart{Bounds=at,Picture=pic,Window=w});
                    }
                    Trace("Restore swipe: "+parts.Count+" of "+restoring.Count+" windows");
                    if(parts.Count==0){UncloakSwipeWindows();return;}
                    Rectangle area=parts[0].Bounds;foreach(var part in parts)area=Rectangle.Union(area,part.Bounds);
                    // The windows are still hidden, so the screen there is what
                    // lies behind them.
                    try{DwmFlush();}catch{}
                    var back=new Bitmap(area.Width,area.Height,System.Drawing.Imaging.PixelFormat.Format32bppPArgb);
                    using(Graphics g=Graphics.FromImage(back)){
                        IntPtr dst=g.GetHdc(),src=GetDC(IntPtr.Zero);
                        try{BitBlt(dst,0,0,area.Width,area.Height,src,area.X,area.Y,0x00CC0020|0x40000000);}
                        finally{ReleaseDC(IntPtr.Zero,src);g.ReleaseHdc(dst);}
                    }
                    // Restored windows come back in front (still hidden), so the
                    // wipe never ends with them dropping behind another app.
                    foreach(ForgeWindow w in restoring)
                        if(!w.IsDisposed&&w.WindowState!=FormWindowState.Minimized)w.BringToFront();
                    if(restoring.Count>0)BringSnapGroupToFront(restoring[0]);
                    var cloaked=new List<ForgeWindow>(swipeCloaked);swipeCloaked.Clear();
                    RunSwipe(parts,true,back);
                    swipeCloaked.AddRange(cloaked);
                }catch(Exception error){Trace("Restore swipe unavailable: "+error.Message);StopSwipe();}
            }));
        }catch(Exception error){Trace("Restore swipe unavailable: "+error.Message);StopSwipe();}
    }
    private static void RunSwipe(List<SwipePart> parts,bool restore,Bitmap back){RunSwipe(parts,restore,back,false);}
    private static void RunSwipe(List<SwipePart> parts,bool restore,Bitmap back,bool toCentre)
    {
        StopSwipe();
        Rectangle area=parts[0].Bounds;foreach(var part in parts)area=Rectangle.Union(area,part.Bounds);
        // The thread draws from its own copies: the windows' pictures may be
        // replaced on the UI thread while it plays.
        var own=new List<SwipePart>();
        foreach(var part in parts)own.Add(new SwipePart{Bounds=part.Bounds,Picture=part.Picture==null?null:(Bitmap)part.Picture.Clone(),Window=part.Window});
        bool needLive=restore&&!toCentre&&own.Any(x=>x.Picture==null&&x.Window!=null);
        // Snap/unsnap: cover, hold while the page redraws under the orange,
        // then uncover; minimize/restore: one pass then a hold.
        double duration=toCentre?300:320,hold=toCentre?0:140,middle=toCentre?240:0;
        ForgeWindow ui=Application.OpenForms.OfType<ForgeWindow>().FirstOrDefault(f=>!f.IsDisposed&&f.IsHandleCreated);
        var run=new SwipeRun();swipeRun=run;
        var firstShown=new System.Threading.ManualResetEvent(false);
        var revealed=new System.Threading.ManualResetEvent(false);
        // A restore holds its last frame until the pages have drawn again:
        // after some minimizes a page needs a few frames to come back.
        var painted=new PaintWait();
        bool revealAsked=false;
        Action reveal=delegate{
            if(revealAsked)return;revealAsked=true;
            // Cloaked windows show again on the UI thread, which owns them.
            try{
                if(ui!=null&&!ui.IsDisposed)ui.BeginInvoke(new Action(delegate{
                    if(swipeRun==run){
                        var shown=new List<ForgeWindow>(swipeCloaked);
                        UncloakSwipeWindows();
                        if(restore)AskPagesPainted(shown,painted);else painted.Done.Set();
                    }else painted.Done.Set();
                    revealed.Set();
                }));
                else revealed.Set();
            }catch{revealed.Set();}
        };
        var thread=new System.Threading.Thread(delegate(){
            LayeredOverlay layer=null;Bitmap frame=null;
            try{
                layer=new LayeredOverlay();layer.Opaque=restore;
                frame=new Bitmap(area.Width,area.Height,System.Drawing.Imaging.PixelFormat.Format32bppPArgb);
                Action<double> draw=p=>{
                    using(Graphics g=Graphics.FromImage(frame)){
                        g.CompositingMode=System.Drawing.Drawing2D.CompositingMode.SourceCopy;
                        if(back!=null)g.DrawImageUnscaled(back,0,0);else g.Clear(Color.Transparent);
                        g.CompositingMode=System.Drawing.Drawing2D.CompositingMode.SourceOver;
                        foreach(var part in own){
                            var at=new Rectangle(part.Bounds.X-area.X,part.Bounds.Y-area.Y,part.Bounds.Width,part.Bounds.Height);
                            if(toCentre)DrawCentreWipePart(g,part,at,p);else DrawSwipePart(g,part,at,p,restore);
                        }
                    }
                    layer.Present(frame,area.Location);
                };
                // Snap/unsnap starts fully orange: covered the moment it moves.
                draw(toCentre?0.5:0);
                try{DwmFlush();DwmFlush();}catch{}
                firstShown.Set();
                var clock=System.Diagnostics.Stopwatch.StartNew();double paused=0;
                while(!run.Cancel){
                    Application.DoEvents();
                    double ms=clock.Elapsed.TotalMilliseconds-paused;
                    if(needLive&&ms>=duration/2){
                        // Fully orange: show the windows under it, wait for their
                        // pages, picture them live, then uncover that picture.
                        needLive=false;double held=clock.Elapsed.TotalMilliseconds;
                        draw(0.5);try{DwmFlush();}catch{}
                        reveal();
                        if(revealed.WaitOne(700))painted.Done.WaitOne(500);
                        var pictured=new System.Threading.ManualResetEvent(false);
                        try{
                            ui.BeginInvoke(new Action(delegate{
                                try{
                                    foreach(var part in own){
                                        if(part.Picture!=null||part.Window==null||part.Window.IsDisposed)continue;
                                        try{part.Window.Refresh();part.Picture=part.Window.CaptureSelf();}catch{}
                                    }
                                }finally{pictured.Set();}
                            }));
                            pictured.WaitOne(400);
                        }catch{}
                        paused+=clock.Elapsed.TotalMilliseconds-held;
                        ms=clock.Elapsed.TotalMilliseconds-paused;
                    }
                    // Hidden windows come back only once the orange has surely
                    // been on screen: under it, never in front of it.
                    if((restore&&ms>=duration/2)||(toCentre&&ms>=70))reveal();
                    double at=ms;
                    if(middle>0){
                        double half=duration/2;
                        if(at<middle)at=half;else at=at-middle+half;
                        if(ms<middle){draw(0.5);try{DwmFlush();}catch{}continue;}
                    }
                    if(at<duration){draw(at/duration);try{DwmFlush();}catch{}continue;}
                    draw(1);
                    if(at>=duration+hold){
                        // Never leave before the windows are really back
                        // under the last frame (a busy UI thread shows them late).
                        reveal();
                        if(!run.Cancel&&revealed.WaitOne(700)){
                            if(restore)painted.Done.WaitOne(500);
                            try{DwmFlush();DwmFlush();}catch{}
                        }
                        break;
                    }
                    try{DwmFlush();}catch{}
                }
            }catch(Exception error){Trace("Swipe stopped: "+error.Message);}
            finally{
                firstShown.Set();reveal();
                try{if(layer!=null){layer.HideOverlay();layer.Dispose();}}catch{}
                if(frame!=null)frame.Dispose();if(back!=null)back.Dispose();
                foreach(var part in own)if(part.Picture!=null)part.Picture.Dispose();
                if(swipeRun==run)swipeRun=null;
            }
        });
        thread.IsBackground=true;thread.SetApartmentState(System.Threading.ApartmentState.STA);
        run.Thread=thread;thread.Start();
        // The orange is on screen before the caller goes on (a still picture
        // or hidden windows may be let go next).
        firstShown.WaitOne(400);
    }
    // Snap/unsnap redraw: the orange closes in from all four outer edges to
    // the centre (over the old picture), then shrinks away into the centre,
    // leaving the window as it now is.
    private static void DrawCentreWipePart(Graphics g,SwipePart part,Rectangle r,double p)
    {
        if(r.Width<=0||r.Height<=0)return;
        Func<double,double> ease=x=>{x=Math.Max(0,Math.Min(1,x));return x*x*(3-2*x);};
        bool covering=p<0.5;
        double t=ease(covering?p/0.5:(p-0.5)/0.5);
        var orange=FrameBarColor;
        float halfW=r.Width/2f,halfH=r.Height/2f,cx=r.X+halfW,cy=r.Y+halfH;
        int fade=Math.Max(18,Math.Min(70,Math.Min(r.Width,r.Height)/6));
        g.SetClip(r);
        try{
            if(covering){
                if(part.Picture!=null)g.DrawImage(part.Picture,r.X,r.Y,r.Width,r.Height);
                // The uncovered middle shrinks to nothing; orange outside it.
                float k=(float)(1-t);
                RectangleF hole=new RectangleF(cx-halfW*k,cy-halfH*k,r.Width*k,r.Height*k);
                using(var fill=new SolidBrush(orange)){
                    var region=new Region(r);region.Exclude(hole);g.FillRegion(fill,region);region.Dispose();
                }
                DrawWipeEdge(g,hole,fade,orange,false);
            }else{
                // The orange shrinks into the centre; the window shows around it.
                float k=(float)(1-t);
                RectangleF block=new RectangleF(cx-halfW*k,cy-halfH*k,r.Width*k,r.Height*k);
                if(block.Width>0.5f&&block.Height>0.5f){
                    using(var fill=new SolidBrush(orange))g.FillRectangle(fill,block);
                    DrawWipeEdge(g,block,fade,orange,true);
                }
            }
        }finally{g.ResetClip();}
    }
    // A soft edge along a rectangle's border: inside it (fading toward the
    // middle) when covering, outside it (fading outward) when uncovering.
    private static void DrawWipeEdge(Graphics g,RectangleF b,int fade,Color orange,bool outward)
    {
        if(b.Width<1||b.Height<1)return;
        float f=outward?fade:Math.Min(fade,Math.Min(b.Width,b.Height)/2f);if(f<1)return;
        // One ring per pixel, fading evenly all round: the corners fade as
        // well (separate side strips left square notches there), and no
        // gradient brush wraps a stray line onto the far edge.
        var old=g.SmoothingMode;g.SmoothingMode=System.Drawing.Drawing2D.SmoothingMode.None;
        try{
            int n=(int)Math.Ceiling(f);
            for(int k=0;k<n;k++){
                // Outward: just outside the block, fading away from it.
                // Inward: just inside the hole's edge, fading towards its middle.
                float d=outward?k+0.5f:-(k+0.5f);
                var ring=RectangleF.Inflate(b,d,d);
                if(ring.Width<1||ring.Height<1)break;
                double t=(k+0.5)/f;int a=(int)Math.Round(255*(1-t));
                if(a<=0)continue;
                using(var pen=new Pen(Color.FromArgb(Math.Min(255,a),orange),1f))
                    g.DrawRectangle(pen,ring.X,ring.Y,ring.Width,ring.Height);
            }
        }finally{g.SmoothingMode=old;}
    }
    // Pictures of the windows a snap or unsnap may move or resize, taken
    // before it happens; RunSnapWipe plays over the ones that changed.
    private static Dictionary<ForgeWindow,KeyValuePair<Rectangle,Bitmap>> CaptureForSnapWipe(IEnumerable<ForgeWindow> windows)
    {return CaptureForSnapWipe(windows,null);}
    // `moving` are covered in full orange at once (the wipe starts the moment
    // they are let go); the rest keep a still picture of themselves.
    private static Dictionary<ForgeWindow,KeyValuePair<Rectangle,Bitmap>> CaptureForSnapWipe(IEnumerable<ForgeWindow> windows,IEnumerable<ForgeWindow> moving)
    {return CaptureForSnapWipe(windows,moving,null);}
    private static Dictionary<ForgeWindow,KeyValuePair<Rectangle,Bitmap>> CaptureForSnapWipe(IEnumerable<ForgeWindow> windows,IEnumerable<ForgeWindow> moving,IEnumerable<Rectangle> alsoCover)
    {
        var extra=alsoCover==null?new List<Rectangle>():alsoCover.Where(r=>r.Width>0&&r.Height>0).ToList();
        var movingSet=moving==null?new HashSet<ForgeWindow>():new HashSet<ForgeWindow>(moving);
        snapFreezeOrange=movingSet;snapFreezeSplit=false;
        snapFreezeExtra=extra;
        var shots=new Dictionary<ForgeWindow,KeyValuePair<Rectangle,Bitmap>>();
        try{
            foreach(ForgeWindow w in windows.Distinct().ToList()){
                if(w==null||w.IsDisposed||!w.Visible||w.Opacity<=0||w.WindowState==FormWindowState.Minimized)continue;
                shots[w]=new KeyValuePair<Rectangle,Bitmap>(w.Bounds,w.CaptureSelf());
            }
            // A still picture of them stays on screen until the orange is up
            // where they end up: moving, resizing and Windows rebuilding a
            // window (taskbar change) all showed them blank or white first.
            if(shots.Count>0){
                foreach(ForgeWindow w in shots.Keys)w.FreezePageHover();
                Rectangle area=Rectangle.Empty;
                foreach(var pair in shots.Values)area=area.IsEmpty?pair.Key:Rectangle.Union(area,pair.Key);
                foreach(Rectangle r in extra)area=Rectangle.Union(area,r);
                var still=new Bitmap(area.Width,area.Height,System.Drawing.Imaging.PixelFormat.Format32bppPArgb);
                using(Graphics g=Graphics.FromImage(still)){
                    g.Clear(Color.Transparent);
                    using(var fill=new SolidBrush(FrameBarColor))
                    foreach(var item in shots){
                        var at=new Rectangle(item.Value.Key.X-area.X,item.Value.Key.Y-area.Y,item.Value.Key.Width,item.Value.Key.Height);
                        if(movingSet.Contains(item.Key))g.FillRectangle(fill,at);
                        else if(item.Value.Value!=null)g.DrawImage(item.Value.Value,at.X,at.Y,at.Width,at.Height);
                    }
                    using(var fill=new SolidBrush(FrameBarColor))
                    foreach(Rectangle r in extra)g.FillRectangle(fill,r.X-area.X,r.Y-area.Y,r.Width,r.Height);
                }
                StopSwipe();
                var layer=new LayeredOverlay();layer.Opaque=false;
                layer.Present(still,area.Location);still.Dispose();
                snapFreezeLayer=layer;
                try{DwmFlush();}catch{}
            }
        }catch(Exception error){Trace("Snap wipe capture unavailable: "+error.Message);}
        return shots;
    }
    private static LayeredOverlay snapFreezeLayer;
    private static void DropSnapFreeze()
    {
        if(snapFreezeLayer==null)return;
        try{snapFreezeLayer.HideOverlay();snapFreezeLayer.Dispose();}catch{}
        snapFreezeLayer=null;
    }
    // Windows the freeze drew orange: they always wipe, moved or not, so
    // the orange never just vanishes.
    private static HashSet<ForgeWindow> snapFreezeOrange=new HashSet<ForgeWindow>();
    // Extra areas the freeze filled orange (maximize/unmaximize): the wipe
    // starts from all of them, so no orange disappears in one frame.
    private static List<Rectangle> snapFreezeExtra=new List<Rectangle>();
    // Snap/unsnap: old and new places wipe as separate parts (maximize
    // instead wipes one area that spans both).
    private static bool snapFreezeSplit;
    private static void RaiseGroupsUnderFreeze(IEnumerable<ForgeWindow> windows)
    {
        try{
            var done=new HashSet<ForgeWindow>();
            foreach(ForgeWindow w in windows.ToList()){
                if(w==null||w.IsDisposed||!w.Visible||done.Contains(w))continue;
                HashSet<ForgeWindow> group=SnapGroup(w);
                foreach(ForgeWindow m in group)done.Add(m);
                // The moved window stays on top of its group.
                ForgeWindow active=group.FirstOrDefault(m=>snapFreezeOrange.Contains(m))??w;
                if(group.Count>=2)BringSnapGroupToFront(active);
                else if(!w.IsDisposed&&w.Visible&&w.WindowState!=FormWindowState.Minimized)w.BringToFront();
            }
            DwmFlush();
        }catch(Exception error){Trace("Group raise under cover unavailable: "+error.Message);}
    }
    private static void RunSnapWipe(Dictionary<ForgeWindow,KeyValuePair<Rectangle,Bitmap>> before)
    {
        if(before==null){DropSnapFreeze();return;}
        try{
            var parts=new List<SwipePart>();
            foreach(var pair in before){
                ForgeWindow w=pair.Key;Bitmap shot=pair.Value.Value;
                bool changed=w!=null&&!w.IsDisposed&&w.Visible&&w.WindowState!=FormWindowState.Minimized&&
                    (w.Bounds!=pair.Value.Key||snapFreezeOrange.Contains(w));
                if(!changed){if(shot!=null)shot.Dispose();continue;}
                // The old picture only fits when the size is unchanged.
                if(shot!=null&&w.Bounds.Size!=pair.Value.Key.Size){shot.Dispose();shot=null;}
                Rectangle partBounds=w.Bounds;
                if(snapFreezeOrange.Contains(w)&&snapFreezeExtra.Count>0&&snapFreezeSplit){
                    // Snap/unsnap: the old place uncovers on its own (to what
                    // is behind it), the new place uncovers the live window.
                    Rectangle was=pair.Value.Key;
                    if(was!=w.Bounds&&!w.Bounds.Contains(was)){
                        Rectangle rest=was;
                        if(rest.IntersectsWith(w.Bounds)){
                            // Only the part not under the window's new place.
                            if(rest.Left<w.Bounds.Left&&rest.Right<=w.Bounds.Right)rest=Rectangle.FromLTRB(rest.Left,rest.Top,w.Bounds.Left,rest.Bottom);
                            else if(rest.Right>w.Bounds.Right&&rest.Left>=w.Bounds.Left)rest=Rectangle.FromLTRB(w.Bounds.Right,rest.Top,rest.Right,rest.Bottom);
                            else if(rest.Top<w.Bounds.Top&&rest.Bottom<=w.Bounds.Bottom)rest=Rectangle.FromLTRB(rest.Left,rest.Top,rest.Right,w.Bounds.Top);
                            else if(rest.Bottom>w.Bounds.Bottom&&rest.Top>=w.Bounds.Top)rest=Rectangle.FromLTRB(rest.Left,w.Bounds.Bottom,rest.Right,rest.Bottom);
                        }
                        if(rest.Width>0&&rest.Height>0)parts.Add(new SwipePart{Bounds=rest});
                    }
                    if(shot!=null){shot.Dispose();shot=null;}
                }
                else if(snapFreezeOrange.Contains(w)&&snapFreezeExtra.Count>0){
                    partBounds=Rectangle.Union(partBounds,pair.Value.Key);
                    foreach(Rectangle r in snapFreezeExtra)partBounds=Rectangle.Union(partBounds,r);
                    if(shot!=null){shot.Dispose();shot=null;}
                }
                parts.Add(new SwipePart{Bounds=partBounds,Picture=shot});
            }
            // The cover shows every group member in front. Raise the real
            // groups underneath it now, so dropping the still pictures cannot
            // reveal another app's window over a member for a moment.
            RaiseGroupsUnderFreeze(before.Keys);
            // The orange goes up first; the still picture leaves after it, so
            // no frame shows neither.
            if(parts.Count>0)RunSwipe(parts,false,null,true);
            Trace("Snap wipe: "+parts.Count+" of "+before.Count+" windows");
        }catch(Exception error){Trace("Snap wipe unavailable: "+error.Message);StopSwipe();}
        finally{DropSnapFreeze();snapFreezeOrange=new HashSet<ForgeWindow>();snapFreezeExtra=new List<Rectangle>();snapFreezeSplit=false;}
    }
    // One window's swipe at progress p (0..1). Minimize: the orange band
    // wipes down over the picture, then wipes away down to nothing.
    // Restore: the same, upward, ending on the picture.
    private static void DrawSwipePart(Graphics g,SwipePart part,Rectangle r,double p,bool restore)
    {
        int H=r.Height;if(H<=0||r.Width<=0)return;
        int fade=Math.Max(24,Math.Min(90,H/6));
        Func<double,double> ease=x=>{x=Math.Max(0,Math.Min(1,x));return x*x*(3-2*x);};
        bool covering=p<0.5;
        double edge=ease(covering?p/0.5:(p-0.5)/0.5)*(H+fade);
        var orange=FrameBarColor;
        g.SetClip(r);
        try{
            // Picture shows while covering (minimize) or while uncovering (restore).
            if(covering!=restore&&part.Picture!=null)g.DrawImage(part.Picture,r.X,r.Y,r.Width,H);
            // Rows the orange holds, measured from where the swipe starts.
            // Covering: solid behind the edge, fading out ahead of it.
            // Uncovering: gone behind the edge, fading in up to it.
            float solidFrom,solidTo,fadeFrom,fadeTo;bool fadeIn;
            if(covering){solidFrom=0;solidTo=(float)Math.Max(0,edge-fade);fadeFrom=solidTo;fadeTo=(float)edge;fadeIn=false;}
            else{solidFrom=(float)edge;solidTo=H;fadeFrom=(float)Math.Max(0,edge-fade);fadeTo=(float)edge;fadeIn=true;}
            Func<float,float,RectangleF> rows=(a,b)=>restore
                ?new RectangleF(r.X,r.Bottom-b,r.Width,b-a)
                :new RectangleF(r.X,r.Y+a,r.Width,b-a);
            if(solidTo>solidFrom)using(var fill=new SolidBrush(orange))g.FillRectangle(fill,rows(solidFrom,Math.Min(solidTo,H)));
            if(fadeTo>fadeFrom+1){
                RectangleF band=rows(fadeFrom,fadeTo);
                // Alpha runs from the start side of the band to its far side.
                Color nearC=Color.FromArgb(fadeIn?0:255,orange),farC=Color.FromArgb(fadeIn?255:0,orange);
                PointF a=restore?new PointF(0,band.Bottom):new PointF(0,band.Top);
                PointF b=restore?new PointF(0,band.Top-1):new PointF(0,band.Bottom+1);
                using(var grad=new System.Drawing.Drawing2D.LinearGradientBrush(a,b,nearC,farC))g.FillRectangle(grad,band);
            }
        }finally{g.ResetClip();}
    }
    private void AnimateResizeTo(Rectangle target)
    {
        StopResizeAnimation(false);
        resizeAnimBegan=DateTime.UtcNow;
        Rectangle from=Bounds;
        bool grow=target.Width>from.Width||target.Height>from.Height;
        // Continue with the drag preview's own cover (same picture, already
        // on screen), so releasing never shows a different frame.
        ResizeLayer preview=dragLayer;dragLayer=null;
        if(preview!=null)preview.BackUnder.Clear();
        if(dragSettleTimer!=null)dragSettleTimer.Stop();dragPreviewShown=Rectangle.Empty;
        if(preview==null){
            Bitmap shot=CaptureSelf();
            if(shot==null){ApplyResizeTarget(target);return;}
            preview=new ResizeLayer();preview.Owner=this;preview.Frame.Image=shot;
            ConfigureSlices(preview.Frame,forgeResizeEdge);preview.Frame.Band=0;
        }
        resizeLayer=preview;
        resizeLayer.Window.ManualOrder=SnapGroup(this).Any(m=>m!=this&&!m.IsDisposed&&m.Visible);
        resizeLayer.Frame.Reveal=1;resizeLayer.Frame.Wipe=0;
        resizeLayer.Frame.TargetSize=AxisSize(target,forgeResizeEdge);
        resizeLayer.Canvas=Rectangle.Union(from,target);
        if(resizeLayer.FadeInto.Count>0)resizeLayer.Canvas=Rectangle.Union(resizeLayer.Canvas,Rectangle.Union(ExtendEdge(target,forgeResizeEdge,resizeLayer.FadeOutWidth),ExtendEdge(from,forgeResizeEdge,resizeLayer.FadeOutWidth)));
        // Growing starts at the target (the preview already shows it);
        // shrinking starts at the old frame and slides in.
        resizeLayer.Draw(grow?target:from);
        // On its own it shows itself; the group picture of the drag goes.
        if(!resizeLayer.Window.ManualOrder)HideGroupComposite();
        dragPreviewRaised=false;
        // Freeze what is on screen while the neighbours are covered and the
        // reflow moves and resizes them, until each cover is at its new
        // place: nothing shows bare, and no neighbour pops above the orange.
        bool frozen=false;
        // Not needed when every neighbour already has its cover from the drag
        // (shown where it ends up): the freeze alone took ~50 ms per release.
        bool anyMember=false;
        foreach(ForgeWindow member in SnapGroup(this))
            if(member!=this&&!member.IsDisposed&&member.Visible){
                anyMember=true;
                if(!dragPeerLayers.ContainsKey(member)){frozen=true;break;}
            }
        var freezeClock=System.Diagnostics.Stopwatch.StartNew();
        if(frozen){
            // Only where the group is, was, or may go (not the whole screen:
            // capturing and showing all of it was most of the release delay).
            Rectangle work=SpanWorkArea(Rectangle.Union(from,target));
            Rectangle area=Rectangle.Union(from,target);
            foreach(ForgeWindow member in SnapGroup(this))
                if(!member.IsDisposed&&member.Visible){
                    area=Rectangle.Union(area,member.Bounds);
                    ResizeLayer pl;if(dragPeerLayers.TryGetValue(member,out pl)&&!pl.Canvas.IsEmpty)area=Rectangle.Union(area,pl.Canvas);
                }
            if(!resizeLayer.Canvas.IsEmpty)area=Rectangle.Union(area,resizeLayer.Canvas);
            work=Rectangle.Union(work,SpanWorkArea(area));
            // Neighbours may be pushed or stretched to the screen edge.
            if(IsCornerSizingEdge(forgeResizeEdge)){area=work;}
            else if(forgeResizeEdge==WMSZ_LEFT||forgeResizeEdge==WMSZ_RIGHT){area.X=work.X;area.Width=work.Width;}
            else{area.Y=work.Y;area.Height=work.Height;}
            area.Intersect(work);
            FreezeScreen(area);
        }
        double freezeMs=freezeClock.Elapsed.TotalMilliseconds;
        // Every other window in the snap group is covered too: the reflow
        // may move or resize it (the Tools toolbar's title bar redrew in
        // plain view otherwise). Each gets the same treatment as this one.
        foreach(ForgeWindow member in SnapGroup(this)){
            if(member==this||member.IsDisposed||!member.Visible)continue;
            ResizeLayer layer;
            if(dragPeerLayers.TryGetValue(member,out layer)){
                // Continue from the drag preview's picture, where it is shown.
                dragPeerLayers.Remove(member);
                layer.OldBounds=layer.LastAt.IsEmpty?member.Bounds:layer.LastAt;layer.NewBounds=member.Bounds;
            }else{
                Bitmap other=member.CaptureSelf();if(other==null)continue;
                layer=new ResizeLayer();layer.Owner=member;layer.Frame.Image=other;layer.Frame.CornerCut=member.OuterCornerCut;
                layer.Window.ManualOrder=true;
                layer.Canvas=layer.OldBounds=layer.NewBounds=member.Bounds;
                layer.StartBounds=member.Bounds;
            }
            // Growing: neighbours slide out from under this window's orange,
            // so they never paint inside its new area.
            // Shrinking: they stay off its old frame until its edge slides in.
            // Masked under this window from the first frame: growing, under
            // its new frame; shrinking, under its old one (as in the drag).
            layer.ClipOut=grow?target:from;
            resizeGroupLayers.Add(layer);
        }
        // The real window only resizes while fully covered: shrinking up
        // front, growing once the glide reaches the target.
        // The cover already spans the final bounds in both cases, so the real
        // window resizes right away, hidden underneath it.
        resizeApplied=false;
        // The window keeps its cut corner throughout (as when growing); the
        // wipe overlay paints the outline's corner over it instead.
        if(false&&PictureFreeRelease&&OuterCornerCut>0&&(target.Left>from.Left||target.Bottom<from.Bottom)){
            // Decided now, applied with the resize itself (in the
            // position-changing message): changed while the window was
            // still at its old size, the old corner showed a sliver that
            // had never been painted. A shrink smaller than the cut keeps
            // the part of the cut the outline's diagonal still crosses.
            cornerCutSuspended=true;outerCutApplied=-1;
            cornerCutLeg=Math.Max(0,OuterCornerCut-(Math.Max(0,target.Left-from.Left)+Math.Max(0,from.Bottom-target.Bottom)));
        }
        foreach(ResizeLayer leftover in dragPeerLayers.Values)leftover.Close();
        dragPeerLayers.Clear();
        // The drag left the neighbours where they were (preview only); now
        // that their pictures exist, move/resize the real windows once,
        // hidden underneath.
        if(forgeResizeEdge!=0){
            NativeRect settle=new NativeRect();
            settle.Left=target.Left;settle.Top=target.Top;settle.Right=target.Right;settle.Bottom=target.Bottom;
            try{ConstrainSnappedSizing(ref settle,forgeResizeEdge);}
            catch(Exception error){Trace("Neighbour settle unavailable: "+error.Message);}
        }
        // Freeze what is on screen while the reflow moves and resizes the
        // neighbours, until each cover has been moved to its new place:
        // nothing can show bare in between.
        double prepMs=freezeClock.Elapsed.TotalMilliseconds;
        ApplyResizeTarget(target);
        // At its new size, before the wipe can show it.
        if(cornerCutSuspended)ApplyOuterCornerCut(Width,Height);
        if(OuterCornerCut>0){UpdateBottomCornerFills();PaintCornerNow();}
        PeerCornerCuts(-1);
        double applyMs=freezeClock.Elapsed.TotalMilliseconds;
        // The reflow has now moved/resized the neighbours (still hidden under
        // their pictures). Re-draw each cover at its new bounds before any
        // of them can paint: growing edges get the orange, shrinking crops.
        foreach(ResizeLayer layer in resizeGroupLayers){
            ForgeWindow member=layer.Owner;if(member.IsDisposed)continue;
            Rectangle oldB=layer.OldBounds,newB=member.Bounds;
            layer.NewBounds=newB;
            // Kind and side compare with where the window was before the
            // gesture (the preview picture may already be at its new place).
            Rectangle basis=layer.StartBounds.IsEmpty?oldB:layer.StartBounds;
            // Unchanged: still (re)drawn at its real place, in case the drag
            // showed it somewhere else.
            Trace("Forge settle self="+Bounds+" target="+target+" peer was="+basis+" preview="+layer.LastAt+" now="+newB);
            if(newB==oldB&&newB==basis){layer.Canvas=newB;layer.Draw(newB);continue;}
            if(layer.StartBounds.IsEmpty)layer.StartBounds=basis;
            if(layer.ShowPushed(member,newB)){
                layer.PushDx=layer.PushTrail?Math.Max(layer.CroppedBy,layer.TrailBy):layer.CroppedBy;
                layer.Canvas=Rectangle.Union(layer.Canvas.IsEmpty?oldB:layer.Canvas,Rectangle.Union(oldB,layer.PushRect(newB)));
                layer.Draw(layer.PushRect(newB));
                continue;
            }
            // The edge that changed decides the side; a pure move has none.
            int side=0;
            if(newB.Width!=basis.Width)side=newB.Left!=basis.Left?WMSZ_LEFT:WMSZ_RIGHT;
            else if(newB.Height!=basis.Height)side=newB.Top!=basis.Top?WMSZ_TOP:WMSZ_BOTTOM;
            layer.Kind=side==0?0:(newB.Width>basis.Width||newB.Height>basis.Height)?1:2;
            member.ConfigureSlices(layer.Frame,side!=0?side:(newB.X!=oldB.X?WMSZ_RIGHT:WMSZ_BOTTOM));layer.Frame.Band=0;
            layer.Frame.Reveal=layer.Kind==0?0:1;layer.Frame.Wipe=0;
            layer.Frame.TargetSize=AxisSize(newB,side!=0?side:layer.Frame.Side);
            layer.Canvas=Rectangle.Union(layer.Canvas.IsEmpty?oldB:layer.Canvas,Rectangle.Union(oldB,newB));
            // Same timeline as the dragged window: a grow shows the final
            // layout area at once, a shrink holds the old frame until the
            // redraw is ready and then slides.
            // Every neighbour starts where it was: on a grow it slides to its
            // new place right away (from under the orange), on a shrink once
            // the redraw is ready.
            layer.Draw(oldB);
        }
        if(frozen||anyMember){
            // Grow: neighbours slide out from under this window's orange, so
            // the cover is on top; shrink: neighbours are on top.
            // This window on top, its neighbours right under it (one stacking
            // pass, the same order every frame uses).
            var order=new List<ResizeLayer>();
            if(resizeLayer!=null)order.Add(resizeLayer);
            order.AddRange(resizeGroupLayers);
            OrderLayers(order);
            UnfreezeScreen();
        }
        Trace("Forge release setup freeze="+(int)freezeMs+" prep="+(int)prepMs+" apply="+(int)applyMs+" total="+(int)freezeClock.Elapsed.TotalMilliseconds);
        int captureTries=0;double paintWaitMs=-1;
        // Neither direction slides on release: the cover stays exactly as the
        // drag preview showed it (grow: at the target; shrink: at the old
        // frame) until the window has redrawn underneath.
        Rectangle cover=grow?target:from;
        resizeAnimFrom=cover;resizeAnimTo=target;
        // No slide on release in either direction: a shrink's edge slides in
        // later, once the redrawn window is ready (the inverse of a grow).
        resizeAnimStart=DateTime.UtcNow.AddMilliseconds(-ResizeGlideMs);
        DateTime heldSince=DateTime.MinValue,fadeStart=DateTime.MinValue,released=DateTime.UtcNow;
        bool holdDrawn=false;
        // Progress shown so far: each drawn frame may advance it only so
        // far, so slow frames slow the reveal down instead of skipping to
        // the end (half-cleared orange then snapping to the final windows).
        double shownF=0;
        // Shrink: where this window is solid on both the last frame and
        // this one (its motion-blurred edge in between is see-through, so
        // neighbours must still draw there).
        Rectangle shrinkSolid=Rectangle.Empty;
        int revealFrames=0;
        var frameClock=new System.Diagnostics.Stopwatch();double drawMs=0,composeMs=0;
        ResizeFrame.ProfileRender=0;ResizeFrame.ProfileSmear=0;ResizeFrame.ProfileCopy=0;
        ResizeFrame.ProfileMotion=0;ResizeFrame.ProfileShow=0;ResizeFrame.ProfileLayer=0;ResizeFrame.ProfileSamples=0;ResizeFrame.ProfileWipe=0;
        // A grow with snapped neighbours runs on the shrink's timeline (its
        // inverse), with everything that moves under solid orange.
        bool groupGrow=grow&&resizeGroupLayers.Count>0;
        // The orange has to clear across the whole new area: a big grow gets
        // a little more time, or a large orange block vanishes in a frame.
        int grownBy=Math.Max(0,AxisSize(target,forgeResizeEdge)-AxisSize(from,forgeResizeEdge));
        double revealMs=(grow&&!groupGrow?ResizeFadeMs:ShrinkRevealMs)+(grow?Math.Min(120.0,grownBy*0.3):0);
        // Slides start the moment the mouse is let go, with the pictures
        // already on screen: the redrawn window is captured while the edge
        // swipes, and the orange only clears once that picture is in.
        // A shrink on its own: the grow's method mirrored (orange wiped in).
        bool solidShrink=PictureFreeRelease&&!grow&&resizeGroupLayers.Count==0;
        resizeLayer.Frame.SolidShrink=solidShrink;
        if(solidShrink)resizeLayer.Frame.Wipe=0;
        bool slideTimeline=(!grow||groupGrow)&&!solidShrink;
        bool captured=false;double capF=-1;bool finalDrawn=false;
        if(groupComposite!=null&&!groupComposite.IsDisposed)groupComposite.Alpha=255;
        resizeAnimTimer=new System.Windows.Forms.Timer();resizeAnimTimer.Interval=10;
        // Takes the redrawn pictures once the page has painted and settled;
        // false while it is not ready yet.
        Func<DateTime,bool> tryCapture=null;
        tryCapture=now=>{
                if(heldSince==DateTime.MinValue)heldSince=now;
                if(PictureFreeRelease){
                    DateTime last=resizePaintedAt;bool all=resizePaintedAt>=resizeAnimRequested;
                    foreach(ResizeLayer layer in resizeGroupLayers){
                        ForgeWindow o=layer.Owner;if(o==null||o.IsDisposed||o==this)continue;
                        if(o.resizePaintedAt<o.resizeAnimRequested)all=false;else if(o.resizePaintedAt>last)last=o.resizePaintedAt;
                    }
                    // A frame for the compositor to show it, or give up waiting.
                    if((!all||(now-last).TotalMilliseconds<16)&&(now-heldSince).TotalMilliseconds<250)return false;
                    if(paintWaitMs<0)paintWaitMs=(now-heldSince).TotalMilliseconds;
                    return true;
                }
                bool painted=resizePaintedAt>=resizeAnimRequested&&(now-resizePaintedAt).TotalMilliseconds>16;
                if(!painted&&(now-heldSince).TotalMilliseconds<150)return false;
                if(paintWaitMs<0)paintWaitMs=(now-heldSince).TotalMilliseconds;
                captureTries++;
                Bitmap fresh=CaptureSelf();
                if(fresh==null){StopResizeAnimation(false);return false;}
                long sig=PictureSignature(fresh);
                var memberShots=new List<Bitmap>();
                bool waitMembers=(now-heldSince).TotalMilliseconds<GroupSettleMs;
                foreach(ResizeLayer layer in resizeGroupLayers){
                    Bitmap shot=null;
                    if(!layer.Owner.IsDisposed){
                        if(!layer.Reused&&layer.Kind==0&&layer.NewBounds.Size==layer.OldBounds.Size&&layer.Frame.Image!=null)shot=new Bitmap(layer.Frame.Image);
                        else{shot=layer.Owner.CaptureSelf();if(shot!=null&&waitMembers)sig=sig*31+PictureSignature(shot);}
                    }
                    memberShots.Add(shot);
                }
                Action dropShots=()=>{foreach(Bitmap b in memberShots)if(b!=null)b.Dispose();};
                if((sig!=resizeLastSignature||resizeStableSince==DateTime.MinValue)&&(now-heldSince).TotalMilliseconds<200){
                    if(sig!=resizeLastSignature){resizeLastSignature=sig;resizeStableSince=now;}
                    if((now-resizeStableSince).TotalMilliseconds<20){fresh.Dispose();dropShots();return false;}
                }
                resizeLastSignature=0;resizeStableSince=DateTime.MinValue;
                Rectangle final=Bounds;
                resizeLayer.Canvas=Rectangle.Union(resizeLayer.Canvas,final);
                resizeLayer.Frame.NewImage=fresh;resizeAnimTo=final;
                cover=final;
                for(int li=0;li<resizeGroupLayers.Count;li++){
                    ResizeLayer layer=resizeGroupLayers[li];
                    if(layer.Owner.IsDisposed){layer.Window.HideOverlay();if(memberShots[li]!=null)memberShots[li].Dispose();continue;}
                    layer.NewBounds=layer.Owner.Bounds;
                    layer.Canvas=Rectangle.Union(layer.Canvas,layer.NewBounds);
                    layer.Frame.NewImage=memberShots[li];
                }
                return true;
        };
        resizeAnimTimer.Tick+=(s,a)=>{
            if(resizeLayer==null||IsDisposed){StopResizeAnimation(false);return;}
            DateTime now=DateTime.UtcNow;
            if(PictureFreeRelease){
                // Every window the same: pictures with strips held until the
                // real windows (moved underneath) have painted, then only the
                // orange is drawn, wiping off them.
                Action<double,bool> drawAll=(w,orangeOnly)=>{
                    ResizeLayer.Tick++;
                    ResizeFrame.OrangeOnly=orangeOnly;
                    try{
                        DrawDelta(resizeLayer,from,resizeApplied?Bounds:target,w);
                        foreach(ResizeLayer layer in resizeGroupLayers){
                            if(layer.Owner==null||layer.Owner.IsDisposed){layer.Window.HideOverlay();continue;}
                            Rectangle was=layer.StartBounds.IsEmpty?layer.OldBounds:layer.StartBounds;
                            Rectangle to=resizeApplied?layer.Owner.Bounds:(layer.NewBounds.IsEmpty?layer.Owner.Bounds:layer.NewBounds);
                            DrawDelta(layer,was,to,w);
                        }
                        var order=new List<ResizeLayer>();order.Add(resizeLayer);order.AddRange(resizeGroupLayers);
                        OrderLayers(order);
                    }finally{ResizeFrame.OrangeOnly=false;}
                };
                if(!resizeApplied){drawAll(0,false);ApplyResizeTarget(target);}
                if(!captured){
                    if(!tryCapture(now))return;
                    captured=true;
                    // The windows' own frame (bars, corner triangles) is
                    // painted now, while the pictures still cover everything:
                    // painted during the wipe it showed through the orange
                    // as a flicker.
                    foreach(ForgeWindow member in SnapGroup(this)){
                        if(member.IsDisposed)continue;
                        member.UpdateBottomCornerFills();member.PaintResizeChromeNow();
                    }
                    fadeStart=DateTime.UtcNow;shownF=0;
                    // The held frame again at the final places, then the wipe.
                    drawAll(0,false);
                    return;
                }
                double fw=Math.Min(1.0,(now-fadeStart).TotalMilliseconds/revealMs);
                fw=Math.Min(fw,shownF+1.0/3+1e-6);shownF=fw;revealFrames++;
                frameClock.Restart();
                PeerCornerCuts(fw);
                if(fw>=1.0)SuspendCornerCut(false);
                else if(cornerCutSuspended){
                    // Same rounding as the strip drawing (RenderDelta).
                    double sw=fw*fw*(3-2*fw);
                    Rectangle nb=Bounds;
                    int keepL=from.X<nb.X?(int)Math.Round((nb.X-from.X)*(1-sw)):0;
                    int keepB=from.Bottom>nb.Bottom?(int)Math.Round((from.Bottom-nb.Bottom)*(1-sw)):0;
                    FollowCornerCut(keepL+keepB);
                }
                drawAll(fw,true);
                drawMs+=frameClock.Elapsed.TotalMilliseconds;
                if(fw>=1.0){
                    Trace("Forge reveal hold="+(int)(fadeStart-released).TotalMilliseconds+"ms paintwait="+(int)paintWaitMs+" frames="+revealFrames+
                        " ms="+(int)(now-fadeStart).TotalMilliseconds+" planned="+(int)revealMs+" draw/frame="+(int)(drawMs/Math.Max(1,revealFrames))+" [strips]");
                    StopResizeAnimation(false);
                }
                return;
            }
            if(fadeStart==DateTime.MinValue){
                double k=Math.Min(1.0,(now-resizeAnimStart).TotalMilliseconds/ResizeGlideMs),e=1-Math.Pow(1-k,3);
                Func<int,int,int> mix=(x,y)=>(int)Math.Round(x+(y-x)*e);
                Rectangle r=new Rectangle(mix(resizeAnimFrom.Left,resizeAnimTo.Left),mix(resizeAnimFrom.Top,resizeAnimTo.Top),
                    mix(resizeAnimFrom.Width,resizeAnimTo.Width),mix(resizeAnimFrom.Height,resizeAnimTo.Height));
                resizeLayer.Frame.Reveal=1;
                // No smear while waiting for the redraw: nothing moves yet.
                if(k<1.0||!holdDrawn){
                    resizeLayer.Frame.Smear=0f;
                    // Held exactly where the preview left it until the redraw.
                    resizeLayer.DrawMotion(cover);
                    if(resizeLayer.Window.ManualOrder){
                        var held=new List<ResizeLayer>();held.Add(resizeLayer);held.AddRange(resizeGroupLayers);
                        ComposeLayers(held);
                    }
                    if(k>=1.0)holdDrawn=true;
                }
                if(k<1.0)return;
                if(!resizeApplied)ApplyResizeTarget(target);
                if(slideTimeline){
                    // Swipe now: the edge slides to the target straight away.
                    if(!grow)cover=target;
                }else{
                    // Grow on its own: the orange already fills the new
                    // area; it clears once the redraw is in.
                    if(!tryCapture(now))return;
                    captured=true;capF=0;
                }
                fadeStart=now;
            }
            if(!captured&&tryCapture(now)){captured=true;capF=shownF;}
            if(resizeLayer==null)return;
            // A grow with snapped neighbours runs on the shrink's timeline
            // (its inverse): neighbours slide out, then the band clears.
            double f=Math.Min(1.0,(now-fadeStart).TotalMilliseconds/revealMs);
            // Until the redrawn picture is in, the swipe may finish but the
            // orange does not start clearing.
            if(!captured)f=Math.Min(f,ShrinkSlidePart);
            // The orange clears over at least three frames, however slow they
            // are (cleared in one, a full band vanished at once: a flash).
            double stepCap=MaxRevealStep;
            if(slideTimeline&&shownF>=ShrinkSlidePart-1e-6)stepCap=Math.Min(stepCap,(1-ShrinkSlidePart)/3+1e-6);
            if(!slideTimeline)stepCap=Math.Min(stepCap,1.0/3+1e-6);
            if(slideTimeline&&shownF<ShrinkSlidePart&&shownF+stepCap>ShrinkSlidePart)f=Math.Min(f,ShrinkSlidePart);
            f=Math.Min(f,shownF+stepCap);shownF=f;revealFrames++;
            frameClock.Restart();
            ResizeLayer.Tick++;
            // Picture-free: once the swipe is over and the real windows have
            // redrawn underneath, only the orange is drawn, wiping off them.
            bool orangeWipe=false;
            if(PictureFreeRelease){
                double P=ShrinkSlidePart;
                bool clearing=slideTimeline?f>P+1e-6:f>0;
                if(clearing&&finalDrawn)orangeWipe=true;
                else{
                    f=slideTimeline?Math.Min(f,P):0;
                    if(!slideTimeline||f>=P-1e-6)finalDrawn=true;
                }
            }
            ResizeFrame.OrangeOnly=orangeWipe;
            try{

            // Motion blur only while something moves: it rises as the motion
            // starts and is gone when it stops. A shrink (and neighbours)
            // move during the slide; a grow's orange clears over the whole time.
            double slidePart=Math.Min(1.0,f/ShrinkSlidePart);
            float slideSmear=(float)Math.Sin(Math.PI*slidePart);
            resizeLayer.Frame.Smear=grow?(float)Math.Sin(Math.PI*f):slideSmear;
            // Every draw puts that cover on top. A grow's neighbours slide out
            // from under this window's orange, so they are drawn first and the
            // orange last (drawn after it, a neighbour popped up over the
            // orange at its old place on release: the flash). A shrink's
            // neighbours ride over the edge, so they are drawn last.
            Action drawGroup=()=>{
                foreach(ResizeLayer layer in resizeGroupLayers){
                    if(layer.Frame.NewImage==null&&!(layer.PushDx>0&&layer.Original!=null))continue;
                    // Moved or resized (against where it was before the
                    // gesture): motion blur while it settles.
                    Rectangle was=layer.StartBounds.IsEmpty?layer.OldBounds:layer.StartBounds;
                    layer.Frame.Smear=layer.NewBounds!=was?slideSmear:0f;
                    layer.Frame.FadedGrow=false;layer.Frame.SeamGlow=false;
                    // A neighbour that grows gets the grow treatment (its rim
                    // and orange like a growing window), others slide.
                    // While this window shrinks, a neighbour growing into its
                    // space stays covered by its orange until the edge has
                    // slid in, then reveals (the shrink's own order).
                    if(layer.PushDx>0&&layer.Original!=null){
                        double P=ShrinkSlidePart,slide=Math.Min(1.0,f/P),e=slide*slide*(3-2*slide);
                        layer.SetPushCrop(layer.Owner,layer.NewBounds,(int)Math.Round(layer.PushDx*(1-e)));
                        // Growing left: the orange in its picture narrows with
                        // the shrinking window's band as it slides, so no
                        // block is left standing alone to vanish at the end.
                        if(layer.PushSlide)layer.Frame.FadeAtLeast=(int)Math.Round(GrowFade*(1-e));
                        // Masked only where the shrinking window is solid this
                        // frame (as any neighbour growing into its space):
                        // masked from its whole old frame, a gap opened behind
                        // the sliding edge and the orange vanished at once.
                        if(layer.PushSlide&&!grow)layer.ClipOut=shrinkSolid;
                        layer.Frame.Blend=f<=P?0:(f-P)/(1-P);
                        if(layer.Squeezed&&layer.EdgeCoverSide!=0)
                            layer.EdgeCoverAlpha=f>=1.0?0f:(float)(1-Smooth01(layer.Frame.Blend));
                        // The content slides: smear it along the slide, and
                        // keep the smear through the handover to the real
                        // picture so the two never show as sharp copies.
                        layer.Frame.Smear=f>=1.0?0f:(float)Math.Max(slideSmear,Math.Sin(Math.PI*Math.Min(1.0,f)));
                        Rectangle pr=layer.PushRect(layer.NewBounds);
                        if(f>=1.0)layer.Draw(pr);else layer.DrawMotion(pr);
                    }else{
                        // Same as a window resized on its own: a grow's
                        // orange clears over the whole time, blurred.
                        // Masked under the shrinking window only where it is
                        // solid this frame.
                        if(!grow)layer.ClipOut=shrinkSolid;
                        // Growing into a shrinking window's space: its orange
                        // stays solid while that edge slides in (the move is
                        // hidden), then clears like any grow.
                        if(!grow&&layer.Kind==1){
                            // The shrinking window's own animation, mirrored:
                            // the edge slides with its edge (same easing and
                            // timing) from where it was before the gesture,
                            // orange held, then cleared on the same schedule.
                            if(!layer.StartBounds.IsEmpty)layer.OldBounds=layer.StartBounds;
                            double P=ShrinkSlidePart,clear=f<=P?0:(f-P)/(1-P);
                            layer.Frame.Smear=(float)Math.Max(slideSmear,Math.Sin(Math.PI*clear));
                            // Its edge against the shrinking window (bar and
                            // corner triangle) stays under orange that fades
                            // with the clear, never popping in sharp.
                            layer.EdgeCoverSide=layer.Frame.Side;
                            layer.EdgeCoverWidth=layer.Owner.EdgeBand(layer.Frame.Side)+40;
                            layer.EdgeCoverAlpha=f>=1.0?0f:(float)(1-Smooth01(clear));
                            DrawGroupReveal(layer,false,f);
                        }else{
                            if(layer.Kind==1)layer.Frame.Smear=(float)Math.Max(layer.Frame.Smear,Math.Sin(Math.PI*f));
                            DrawGroupReveal(layer,layer.Kind==1,f);
                        }
                    }
                }
            };
            if(grow)drawGroup();
            if(grow){
                resizeLayer.Frame.Blend=f;
                if(resizeLayer.FadeInto.Count>0){
                    // The orange's outer fade goes as the neighbours slide away.
                    // Held until the neighbours have redrawn behind it,
                    // then gone with the reveal.
                    resizeLayer.FadeAmount=(float)(1-Smooth01(f));
                    if(f>=1.0)resizeLayer.FadeInto.Clear();
                }
                if(f>=1.0)resizeLayer.Draw(cover);else resizeLayer.DrawMotion(cover);
            }else{
                // Shrink: the edge slides in (eased) while the new layout fades
                // in, then the solid band at the edge clears outward.
                if(solidShrink){
                    // Held at the old frame; the orange wipes in to the new edge.
                    resizeLayer.Frame.Smear=0f;resizeLayer.Frame.Wipe=f;
                    if(resizeLayer.FadeInto.Count>0){resizeLayer.FadeAmount=(float)(1-Smooth01(f));if(f>=1.0)resizeLayer.FadeInto.Clear();}
                    resizeLayer.Draw(from);
                    goto drawnShrink;
                }
                double slide=Math.Min(1.0,f/ShrinkSlidePart),e=slide*slide*(3-2*slide);
                Func<int,int,int> mixS=(x,y)=>(int)Math.Round(x+(y-x)*e);
                Rectangle at=new Rectangle(mixS(from.Left,cover.Left),mixS(from.Top,cover.Top),
                    mixS(from.Width,cover.Width),mixS(from.Height,cover.Height));
                Rectangle prevAt=resizeLayer.LastAt;
                shrinkSolid=prevAt.IsEmpty?at:Rectangle.Intersect(at,prevAt);
                // Well in from the edge as well: its motion blur spreads the
                // edge's see-through part inward.
                if(!shrinkSolid.IsEmpty)shrinkSolid=ShrinkEdge(shrinkSolid,forgeResizeEdge,48);
                // The new layout fades in from when it was captured, over at
                // least a fifth of the timeline (never in one frame).
                resizeLayer.Frame.Blend=!captured?0:Math.Min(1.0,Math.Max(0,(f-capF)/Math.Max(0.2,ShrinkSlidePart-capF)));
                resizeLayer.Frame.Wipe=f<=ShrinkSlidePart?0:(f-ShrinkSlidePart)/(1-ShrinkSlidePart);
                if(resizeLayer.FadeInto.Count>0){
                    resizeLayer.FadeAmount=(float)(1-Smooth01(f));
                    if(f>=1.0)resizeLayer.FadeInto.Clear();
                }
                if(f>=1.0)resizeLayer.Draw(at);else resizeLayer.DrawMotion(at);
                // Neighbours growing into the space follow the sliding edge
                // instead of covering this window's fade.
                drawnShrink:;
            }
            if(!grow)drawGroup();
            drawMs+=frameClock.Elapsed.TotalMilliseconds;frameClock.Restart();
            {
                var order=new List<ResizeLayer>();
                order.Add(resizeLayer);
                order.AddRange(resizeGroupLayers);
                // Orange wipe: only what was drawn this frame (a layer left
                // undrawn still holds its picture).
                if(orangeWipe)order.RemoveAll(l=>l.DrawnTick!=ResizeLayer.Tick);
                OrderLayers(order);
            }
            }finally{ResizeFrame.OrangeOnly=false;}
            composeMs+=frameClock.Elapsed.TotalMilliseconds;
            if(f>=1.0)Trace("Forge reveal hold="+(int)(fadeStart-released).TotalMilliseconds+"ms paintwait="+(int)paintWaitMs+" captures="+captureTries+" frames="+revealFrames+
                " ms="+(int)(now-fadeStart).TotalMilliseconds+" planned="+(int)revealMs+
                " draw/frame="+(int)(drawMs/revealFrames)+" compose/frame="+(int)(composeMs/revealFrames)+
                " [render="+(int)(ResizeFrame.ProfileRender/revealFrames)+" smear="+(int)(ResizeFrame.ProfileSmear/revealFrames)+
                " copy="+(int)(ResizeFrame.ProfileCopy/revealFrames)+" motion="+(int)(ResizeFrame.ProfileMotion/revealFrames)+
                " samples="+ResizeFrame.ProfileSamples+" layer="+(int)(ResizeFrame.ProfileLayer/revealFrames)+
                " show="+(int)(ResizeFrame.ProfileShow/revealFrames)+" wipe="+(int)(ResizeFrame.ProfileWipe/revealFrames)+"]");
            if(f>=1.0){
                // The pictures were taken with PrintWindow, which draws the
                // corner triangles on request; on screen they only paint when
                // their turn comes, possibly after the cover is gone (the
                // triangle popped in at the very end). Paint them now.
                foreach(ForgeWindow member in SnapGroup(this)){
                    if(member.IsDisposed)continue;
                    member.UpdateBottomCornerFills();member.PaintResizeChromeNow();
                }
                StopResizeAnimation(false);
            }
        };
        resizeAnimTimer.Start();
    }
    // Screen freeze: a still picture of a screen area shown on top of
    // everything while windows are rearranged underneath, then removed.
    private static LayeredOverlay screenFreeze;
    [DllImport("gdi32.dll")] private static extern bool BitBlt(IntPtr dst,int x,int y,int w,int h,IntPtr src,int sx,int sy,int op);
    private static void FreezeScreen(Rectangle area)
    {
        UnfreezeScreen();
        if(area.Width<=0||area.Height<=0)return;
        try{
            using(Bitmap shot=new Bitmap(area.Width,area.Height,System.Drawing.Imaging.PixelFormat.Format32bppPArgb)){
                // CAPTUREBLT: include layered windows (the resize covers), or
                // the picture shows the windows without their covers.
                using(Graphics g=Graphics.FromImage(shot)){
                    IntPtr dst=g.GetHdc(),src=GetDC(IntPtr.Zero);
                    try{BitBlt(dst,0,0,area.Width,area.Height,src,area.X,area.Y,0x00CC0020|0x40000000);}
                    finally{ReleaseDC(IntPtr.Zero,src);g.ReleaseHdc(dst);}
                }
                // Shown opaque: the captured alpha is ignored, so no pass
                // over every pixel is needed.
                screenFreeze=new LayeredOverlay();screenFreeze.Opaque=true;
                screenFreeze.Present(shot,area.Location);
            }
        }catch(Exception error){Trace("Screen freeze unavailable: "+error.Message);UnfreezeScreen();}
    }
    private static void UnfreezeScreen()
    {
        if(screenFreeze==null)return;
        try{screenFreeze.HideOverlay();screenFreeze.Dispose();}catch{}
        screenFreeze=null;
    }
    // Dragging a snapped group: one picture of the whole group follows the
    // mouse as a single window; the real windows move hidden underneath, so
    // their repaints are never seen.
    private static LayeredOverlay groupDragPicture;
    private static Rectangle groupDragPictureFrom;
    private static System.Windows.Forms.Timer groupDragPictureTimer;
    private static void ShowGroupDragPicture(Dictionary<ForgeWindow,Rectangle> group)
    {
        CloseGroupDragPicture();
        if(group==null||group.Count<2)return;
        Rectangle all=Rectangle.Empty;
        foreach(var entry in group){
            if(entry.Key==null||entry.Key.IsDisposed||!entry.Key.Visible)continue;
            all=all.IsEmpty?entry.Value:Rectangle.Union(all,entry.Value);
        }
        if(all.Width<=0||all.Height<=0)return;
        try{
            using(Bitmap picture=new Bitmap(all.Width,all.Height,System.Drawing.Imaging.PixelFormat.Format32bppPArgb)){
                using(Graphics g=Graphics.FromImage(picture)){
                    g.Clear(Color.Transparent);
                    foreach(var entry in group){
                        ForgeWindow w=entry.Key;
                        if(w==null||w.IsDisposed||!w.Visible)continue;
                        using(Bitmap shot=w.CaptureSelf()){
                            if(shot!=null)g.DrawImageUnscaled(shot,entry.Value.X-all.X,entry.Value.Y-all.Y);
                        }
                    }
                }
                groupDragPicture=new LayeredOverlay();
                groupDragPicture.Present(picture,all.Location);
                groupDragPictureFrom=all;
            }
        }catch(Exception error){Trace("Group drag picture unavailable: "+error.Message);CloseGroupDragPicture();}
    }
    private static void MoveGroupDragPicture(Point delta)
    {
        if(groupDragPicture==null||!groupDragPicture.IsHandleCreated)return;
        SetWindowPos(groupDragPicture.Handle,IntPtr.Zero,groupDragPictureFrom.X+delta.X,groupDragPictureFrom.Y+delta.Y,0,0,
            SWP_NOSIZE|SWP_NOZORDER|SWP_NOACTIVATE);
    }
    // After the drop: keep the picture a moment so the windows can repaint
    // at their new place underneath, then lift it.
    private static void ReleaseGroupDragPicture(int delayMs)
    {
        if(groupDragPicture==null)return;
        if(groupDragPictureTimer!=null){groupDragPictureTimer.Stop();groupDragPictureTimer.Dispose();}
        groupDragPictureTimer=new System.Windows.Forms.Timer();groupDragPictureTimer.Interval=Math.Max(10,delayMs);
        groupDragPictureTimer.Tick+=(s,a)=>CloseGroupDragPicture();
        groupDragPictureTimer.Start();
    }
    private static void CloseGroupDragPicture()
    {
        if(groupDragPictureTimer!=null){groupDragPictureTimer.Stop();groupDragPictureTimer.Dispose();groupDragPictureTimer=null;}
        if(groupDragPicture==null)return;
        try{groupDragPicture.HideOverlay();groupDragPicture.Dispose();}catch{}
        groupDragPicture=null;
    }
    // A snapped neighbour's reveal, in step with the dragged window: on a
    // grow everything is already at its new place and only clears; on a
    // shrink neighbours slide with the edge, then clear.
    // The rectangle with its `edge` side pulled in by `by` pixels.
    private static Rectangle ShrinkEdge(Rectangle r,int edge,int by){
        if(edge==WMSZ_LEFT)return Rectangle.FromLTRB(Math.Min(r.Right,r.Left+by),r.Top,r.Right,r.Bottom);
        if(edge==WMSZ_TOP)return Rectangle.FromLTRB(r.Left,Math.Min(r.Bottom,r.Top+by),r.Right,r.Bottom);
        if(edge==WMSZ_BOTTOM)return Rectangle.FromLTRB(r.Left,r.Top,r.Right,Math.Max(r.Top,r.Bottom-by));
        return Rectangle.FromLTRB(r.Left,r.Top,Math.Max(r.Left,r.Right-by),r.Bottom);
    }
    private static void DrawGroupReveal(ResizeLayer layer,bool mainGrow,double f)
    {
        ResizeFrame F=layer.Frame;Rectangle o=layer.OldBounds,n=layer.NewBounds,at;
        double P=ShrinkSlidePart;
        if(mainGrow){
            at=n;
            if(layer.Kind==2){F.Blend=Math.Min(1.0,f/P);F.Wipe=f<=P?0:(f-P)/(1-P);}
            else F.Blend=f;
        }else{
            double slide=Math.Min(1.0,f/P),e=slide*slide*(3-2*slide),clear=f<=P?0:(f-P)/(1-P);
            at=new Rectangle((int)Math.Round(o.X+(n.X-o.X)*e),(int)Math.Round(o.Y+(n.Y-o.Y)*e),
                (int)Math.Round(o.Width+(n.Width-o.Width)*e),(int)Math.Round(o.Height+(n.Height-o.Height)*e));
            if(layer.Kind==1)F.Blend=clear;
            else if(layer.Kind==2){F.Blend=slide;F.Wipe=clear;}
            else F.Blend=slide;
        }
        if(f>=1.0)layer.Draw(at);else layer.DrawMotion(at);
    }
    // How long snapped neighbours that resized may delay the reveal while
    // they settle.
    private const double GroupSettleMs=80;
    private static double Smooth01(double v){v=Math.Max(0,Math.Min(1,v));return v*v*(3-2*v);}
    // Shrink reveal: total time, and the share of it spent sliding the edge
    // in (the rest clears the orange band outward).
    private const int ShrinkRevealMs=140;
    private const double ShrinkSlidePart=0.62;
    // Largest step of reveal progress per drawn frame (at least ~10 frames).
    private const double MaxRevealStep=0.25;
    private DateTime resizePaintedAt=DateTime.MinValue,resizeAnimRequested=DateTime.MinValue,resizeStableSince=DateTime.MinValue;
    private long resizeLastSignature;
    // Cheap fingerprint of a picture (sampled pixels) to tell when it settles.
    private static long PictureSignature(Bitmap bmp)
    {
        long h=1469598103934665603L;
        var data=bmp.LockBits(new Rectangle(0,0,bmp.Width,bmp.Height),System.Drawing.Imaging.ImageLockMode.ReadOnly,
            System.Drawing.Imaging.PixelFormat.Format32bppRgb);
        try{
            int step=Math.Max(1,bmp.Width/64);
            for(int y=0;y<bmp.Height;y+=4){
                IntPtr row=IntPtr.Add(data.Scan0,y*data.Stride);
                for(int x=0;x<bmp.Width;x+=step){h^=Marshal.ReadInt32(row,x*4)&0xFFFFFF;h*=1099511628211L;}
            }
        }finally{bmp.UnlockBits(data);}
        return h==0?1:h;
    }
    // Resize the real window once, then ask the page to report when it has
    // drawn two frames at the new size.
    private void ApplyResizeTarget(Rectangle target)
    {
        if(IsDisposed)return;
        FreezePageHover();
        resizeApplied=true;
        if(Bounds!=target)SetBounds(target.Left,target.Top,target.Width,target.Height,BoundsSpecified.All);
        FinishForgeResize();
        if(resizeLayer!=null)resizeLayer.Window.Raise();
        if(resizeLayer!=null&&resizeLayer.Window.ManualOrder){
            var order=new List<ResizeLayer>();order.Add(resizeLayer);order.AddRange(resizeGroupLayers);
            ComposeLayers(order);
        }
        RequestResizePaint(PictureFreeRelease?forgeResizeStartBounds:Rectangle.Empty);
        // Snapped windows redraw too: each says when it has painted.
        foreach(ResizeLayer layer in resizeGroupLayers)
            if(layer.Owner!=null&&layer.Owner!=this&&!layer.Owner.IsDisposed)
                layer.Owner.RequestResizePaint(PictureFreeRelease?(layer.StartBounds.IsEmpty?layer.OldBounds:layer.StartBounds):Rectangle.Empty);
    }
    // Motion blur on the page's text and buttons while its window resizes:
    // set once with the resize (before the page paints at the new size, so
    // the wipe reveals it blurred) and taken off once the wipe is done.
    // Directional along the axis that changed, stronger the further it went.
    private bool contentBlurred;
    private static string ContentBlurScript(int dx,int dy)
    {
        // Any real resize blurs (small ones a little), stronger with distance.
        double bx=dx<6?0:Math.Min(4.0,0.9+dx/80.0),by=dy<6?0:Math.Min(4.0,0.9+dy/80.0);
        if(bx<=0&&by<=0)return "";
        return "(()=>{let f=document.getElementById('forge-resize-blur');if(!f){const s=document.createElementNS('http://www.w3.org/2000/svg','svg');"+
            "s.setAttribute('width','0');s.setAttribute('height','0');s.style.cssText='position:absolute;width:0;height:0';"+
            "s.innerHTML='<filter id=forge-resize-blur x=-5% y=-5% width=110% height=110%><feGaussianBlur/></filter>';document.documentElement.appendChild(s);f=s.querySelector('filter');}"+
            "f.firstChild.setAttribute('stdDeviation','"+bx.ToString("0.##",System.Globalization.CultureInfo.InvariantCulture)+" "+by.ToString("0.##",System.Globalization.CultureInfo.InvariantCulture)+"');"+
            // On the root element: a filter on <body> makes it the frame for
            // every fixed element (the list edge blurs, menus), which then
            // jumped out of place for the length of the resize.
            "document.documentElement.style.filter='url(#forge-resize-blur)';})();";
    }
    private void EndContentBlur()
    {
        contentBlurred=false;
        try{
            // Always cleared, and the list edges redrawn at the final layout.
            if(view!=null&&view.CoreWebView2!=null)
                view.CoreWebView2.ExecuteScriptAsync("document.documentElement.style.filter='';requestAnimationFrame(()=>window.forgeScrollEdgesRefresh?.(true))");
        }catch(Exception error){Trace("Resize blur clear unavailable: "+error.Message);}
    }
    // Asks the page to say when it has drawn two frames at its current size.
    private void RequestResizePaint(Rectangle was)
    {
        resizeAnimRequested=DateTime.UtcNow;
        string blur="";
        if(!was.IsEmpty){
            Rectangle now=Bounds;
            blur=ContentBlurScript(Math.Abs(now.Width-was.Width),Math.Abs(now.Height-was.Height));
            if(blur.Length>0)contentBlurred=true;
        }
        try{
            if(view!=null&&view.CoreWebView2!=null)
                view.CoreWebView2.ExecuteScriptAsync(blur+"requestAnimationFrame(()=>requestAnimationFrame(()=>{try{chrome.webview.postMessage('forge-resize-painted')}catch(e){}}))");
        }catch(Exception error){Trace("Resize paint check unavailable: "+error.Message);}
    }
    // Release without taking pictures: the swipe runs on the pictures from
    // the start of the drag, the real windows resize underneath, and once
    // their pages say they have painted the whole overlay fades out (one
    // opacity value for the compositor). Set FORGE_CAPTURE_RELEASE=1 for the
    // old capture-and-crossfade release.
    private static readonly bool PictureFreeRelease=Environment.GetEnvironmentVariable("FORGE_CAPTURE_RELEASE")!="1";
    private void StopResizeAnimation(bool unused)
    {
        if(resizeAnimTimer!=null){resizeAnimTimer.Stop();resizeAnimTimer.Dispose();resizeAnimTimer=null;}
        SuspendCornerCut(false);
        PeerCornerCuts(1);
        if(layoutSavePending&&!IsDisposed){
            layoutSavePending=false;
            try{BeginInvoke(new Action(()=>{if(!IsDisposed)PersistWindowLayout();}));}catch(Exception error){Trace("Deferred layout save unavailable: "+error.Message);}
        }
        // Interrupted before a growing window was resized: resize it now.
        // (Never re-apply after it was applied: the snap reflow may have
        // adjusted the bounds on purpose.)
        if(resizeLayer!=null&&!resizeApplied&&!IsDisposed)ApplyResizeTarget(resizeAnimTo);
        bool hadLayers=resizeLayer!=null||resizeGroupLayers.Count>0;
        if(resizeLayer!=null){resizeLayer.Close();resizeLayer=null;}
        foreach(ResizeLayer layer in resizeGroupLayers)layer.Close();
        resizeGroupLayers.Clear();
        if(hadLayers)HideGroupComposite();
        // Last, so nothing above (an interrupted resize re-applied) can set
        // the blur again after it came off.
        foreach(ForgeWindow member in SnapGroup(this))if(!member.IsDisposed)member.EndContentBlur();
    }
    private void FinishForgeResize()
    {
        if(IsDisposed)return;
        var sw=System.Diagnostics.Stopwatch.StartNew();
        // Under the release covers the chrome needn't paint this instant:
        // the cover waits for the repaint before it reveals anything.
        bool covered=resizeLayer!=null;
        foreach(ForgeWindow member in SnapGroup(this))member.PaintResizeChromeNow(!covered);
        double chromeMs=sw.Elapsed.TotalMilliseconds;
        // Same finish as the WM_EXITSIZEMOVE resize branch.
        movingSnapGroupAsUnit=false;
        ReflowResizeSnapGroup();
        double reflowMs=sw.Elapsed.TotalMilliseconds;
        foreach(ForgeWindow member in SnapGroup(this))member.HideResizeCover();
        InvalidateAllNodeFrames();UpdateWorkshopBar();
        double restMs=sw.Elapsed.TotalMilliseconds;
        // Saving the layout (disk) waits until the animation is over: it
        // only delayed the release.
        if(resizeLayer!=null||resizeAnimTimer!=null)layoutSavePending=true;
        else PersistWindowLayout();
        Trace("Forge resize finish bounds="+Bounds.ToString()+" chrome="+(int)chromeMs+" reflow="+(int)(reflowMs-chromeMs)+" rest="+(int)(restMs-reflowMs));
    }
    private static NativeRect ForgeProposedResizeRect(int edge,Rectangle start,
        Point startCursor,Point cursor)
    {
        NativeRect rect=new NativeRect();
        rect.Left=start.Left;rect.Top=start.Top;
        rect.Right=start.Right;rect.Bottom=start.Bottom;
        int dx=cursor.X-startCursor.X,dy=cursor.Y-startCursor.Y;
        // Diagonal resizing stays disabled: a gesture drives one axis only.
        if(IsLeftSizingEdge(edge))rect.Left=start.Left+dx;
        else if(IsRightSizingEdge(edge))rect.Right=start.Right+dx;
        if(IsTopSizingEdge(edge))rect.Top=start.Top+dy;
        else if(IsBottomSizingEdge(edge))rect.Bottom=start.Bottom+dy;
        return rect;
    }
    // While set, the resize constraints only clamp the proposed frame and
    // record in previewPeerBounds where each neighbour would go, leaving every
    // other window where it is (the drag preview).
    private static bool constrainPreviewOnly;
    private bool layoutSavePending;
    // "No maximum" for window sizes: large, but small enough that adding a
    // screen position to it can never overflow (Int32.MaxValue did, which
    // made every toolbar edge drag skip its snapped neighbours).
    private const int NoSizeLimit=1000000;
    private static readonly Dictionary<ForgeWindow,Rectangle> previewPeerBounds=new Dictionary<ForgeWindow,Rectangle>();
    private void ApplyForgeResizeConstraints(ref NativeRect proposed,int sizingEdge)
    {
        Rectangle bounded=ConstrainResizeToArea(proposed.Bounds,Bounds,
            sizingEdge,SpanWorkArea(Bounds),MinimumSize);
        proposed.Left=bounded.Left;proposed.Top=bounded.Top;
        proposed.Right=bounded.Right;proposed.Bottom=bounded.Bottom;
        ConstrainSnappedSizing(ref proposed,sizingEdge);
        bounded=ConstrainResizeToArea(proposed.Bounds,Bounds,sizingEdge,
            Screen.FromRectangle(Bounds).WorkingArea,MinimumSize);
        proposed.Left=bounded.Left;proposed.Top=bounded.Top;
        proposed.Right=bounded.Right;proposed.Bottom=bounded.Bottom;
    }
    // The WMSZ edge a snapped window hangs from by its own attachment edge,
    // or 0 for floating windows and toolbars.
    private static int AttachedSizingEdge(ForgeWindow window)
    {
        if(window==null||String.IsNullOrEmpty(window.attachedTo))return 0;
        if(window.ownEdge=="left")return WMSZ_LEFT;
        if(window.ownEdge=="right")return WMSZ_RIGHT;
        if(window.ownEdge=="top")return WMSZ_TOP;
        if(window.ownEdge=="bottom")return WMSZ_BOTTOM;
        return 0;
    }
    private static int HitTestCodeForSizingEdge(int edge)
    {
        if(edge==WMSZ_LEFT)return HTLEFT;
        if(edge==WMSZ_RIGHT)return HTRIGHT;
        if(edge==WMSZ_TOP)return HTTOP;
        if(edge==WMSZ_TOPLEFT)return HTTOPLEFT;
        if(edge==WMSZ_TOPRIGHT)return HTTOPRIGHT;
        if(edge==WMSZ_BOTTOM)return HTBOTTOM;
        if(edge==WMSZ_BOTTOMLEFT)return HTBOTTOMLEFT;
        return HTBOTTOMRIGHT;
    }
    // Cover only the title bar. The form paints its exposed frame orange
    // during resizing, while the content host remains a separate live surface.
    private void ShowResizeCover()
    {
        if(resizeCover!=null||IsDisposed||!IsHandleCreated||forgeTitleBar==null)return;
        resizeSavedBackColor=BackColor;BackColor=FrameBarColor;
        resizeCover=new ResizeCoverPanel();resizeCover.BackColor=FrameBarColor;
        resizeCover.Enabled=false;resizeCover.Dock=DockStyle.Fill;
        forgeTitleBar.Controls.Add(resizeCover);resizeCover.BringToFront();
        Invalidate(true);
    }
    private void UpdateResizeCover()
    {
        if(resizeCover==null||resizeCover.IsDisposed||forgeTitleBar==null)return;
        if(forgeTitleBar.Controls.GetChildIndex(resizeCover)!=0)resizeCover.BringToFront();
    }
    private void HideResizeCover()
    {
        if(resizeCover==null)return;
        Panel cover=resizeCover;resizeCover=null;
        if(!cover.IsDisposed){if(cover.Parent!=null)cover.Parent.Controls.Remove(cover);cover.Dispose();}
        BackColor=resizeSavedBackColor;
        Invalidate(true);
    }
    private void ReflowResizeSnapGroup()
    {
        ForgeWindow toolbar=ToolbarForGroup(this);
        if(toolbar!=null)FollowConnectedWindows(toolbar);
    }
    private static void RefreshSnapGroupVisual(ForgeWindow seed)
    {
        if(seed==null||seed.IsDisposed)return;
        foreach(ForgeWindow member in SnapGroup(seed)){
            if(member.IsDisposed||!member.IsHandleCreated)continue;
            try{member.Refresh();}catch(Exception error){Trace("Group repaint unavailable: "+error.Message);}
        }
        if(!seed.IsDisposed){try{seed.Refresh();}catch{}}
    }
    private void InvalidateNodeFrame()
    {
        // Snap nodes are painted by the dedicated overlay, so window paint is
        // no longer needed during a drag. Keeping this a no-op removes the
        // repaint churn that made group dragging look like windows fighting.
    }
    private static void InvalidateAllNodeFrames()
    {
        foreach(ForgeWindow item in AllFloatingWindows())item.InvalidateNodeFrame();
    }
    protected override void OnPaintBackground(PaintEventArgs e)
    {
        if(resizeCover!=null&&!resizeCover.IsDisposed){
            using(Brush orange=new SolidBrush(FrameBarColor))e.Graphics.FillRectangle(orange,ClientRectangle);
            return;
        }
        base.OnPaintBackground(e);
        // Paint the frame in the background pass so transparent resize hit
        // areas reveal it. Painting once on the Form avoids independently
        // repainting orange fragments during live resizing.
        int width=ClientSize.Width,height=ClientSize.Height;
        int thickness=ResizeGripThickness,depth=ResizeGripThickness*4;
        if(width<=0||height<=0)return;
        using(Brush orange=new SolidBrush(FrameBarColor)){
            // The corner outside the outer cut is either cut away by the
            // window's shape or (while a resize has the cut lifted) part of
            // the orange outline: never the page background, even for the
            // moment the shape lags behind.
            int oc=OuterCornerCut;
            if(oc>0)e.Graphics.FillPolygon(orange,new Point[]{new Point(0,height-oc-1),new Point(oc+1,height),new Point(0,height)});
            e.Graphics.FillRectangle(orange,depth,0,Math.Max(0,width-2*depth),thickness);
            e.Graphics.FillRectangle(orange,depth,Math.Max(0,height-thickness),Math.Max(0,width-2*depth),thickness);
            e.Graphics.FillRectangle(orange,0,depth,thickness,Math.Max(0,height-2*depth));
            e.Graphics.FillRectangle(orange,Math.Max(0,width-thickness),depth,thickness,Math.Max(0,height-2*depth));
            PaintResizeFrameCorner(e.Graphics,width,height,depth,thickness,true,true,orange);
            PaintResizeFrameCorner(e.Graphics,width,height,depth,thickness,false,true,orange);
            // Fill the frame bands as well as the chamfer at each bottom corner.
            PaintResizeFrameCorner(e.Graphics,width,height,depth,thickness,true,false,orange);
            PaintResizeFrameCorner(e.Graphics,width,height,depth,thickness,false,false,orange);
        }
    }
    // Scrollbars live in the orange rim: while the pointer is over the window,
    // the page's background shines onto the right bar where the scroll thumb
    // would be (and onto the bottom bar for sideways scrolling), as a soft
    // spotlight that fades into the orange at both ends.
    private bool rimBarShown;private double rimVStart,rimVLen,rimHStart,rimHLen;private Color rimBarColor=Color.FromArgb(17,18,26);
    private int rimListTop;
    // A workshop with two side-by-side panes reports the page width they need
    // (device px, 0 when none is shown); the window never goes narrower.
    private Size baseMinimumSize=Size.Empty;
    private void SetContentMinWidth(int pagePx)
    {
        if(IsDisposed||!TopLevel)return;
        if(baseMinimumSize.IsEmpty)baseMinimumSize=MinimumSize;
        int chrome=Math.Max(0,Width-view.Width);
        int want=pagePx>0?Math.Max(baseMinimumSize.Width,Math.Min(pagePx+chrome,Screen.FromControl(this).WorkingArea.Width)):baseMinimumSize.Width;
        if(MinimumSize.Width==want)return;
        MinimumSize=new Size(want,MinimumSize.Height);
        if(WindowState==FormWindowState.Normal&&Width<want){
            Rectangle area=Screen.FromControl(this).WorkingArea;
            int left=Math.Max(area.Left,Math.Min(Left,area.Right-want));
            SetBounds(left,Top,want,Height);
        }
    }
    private void SetRimBar(string data)
    {
        bool wasShown=rimBarShown;
        string[] p=data.Split(',');
        var inv=System.Globalization.CultureInfo.InvariantCulture;
        if(p.Length>=8&&p[0]=="1"){
            rimBarShown=true;
            double.TryParse(p[1],System.Globalization.NumberStyles.Float,inv,out rimVStart);
            double.TryParse(p[2],System.Globalization.NumberStyles.Float,inv,out rimVLen);
            double.TryParse(p[3],System.Globalization.NumberStyles.Float,inv,out rimHStart);
            double.TryParse(p[4],System.Globalization.NumberStyles.Float,inv,out rimHLen);
            int r,g,b;
            if(int.TryParse(p[5],out r)&&int.TryParse(p[6],out g)&&int.TryParse(p[7],out b))
                rimBarColor=Color.FromArgb(Math.Max(0,Math.Min(255,r)),Math.Max(0,Math.Min(255,g)),Math.Max(0,Math.Min(255,b)));
            int top;rimListTop=p.Length>=9&&int.TryParse(p[8],out top)?Math.Max(0,top):0;
        }else rimBarShown=false;
        if(!wasShown&&!rimBarShown)return;
        PlaceRimBars();
    }
    // Each bar is its own small layer over the rim: moving it repaints only
    // itself, never the frame or the controls under it, and the pointer
    // passes straight through to the resize edge below.
    private sealed class RimBarLayer : Control
    {
        public bool Vertical;public Color Spot;
        // No orange bar under it: it is an orange bar itself, glowing out of
        // the page's background the same way.
        public bool OnPage;
        // The whole bar in this layer's coordinates when only part of it
        // is on this window (the rest on the neighbour): the gradient is
        // laid out over all of it and simply cut at the window's edge.
        public Rectangle Full=Rectangle.Empty;
        public RimBarLayer(){
            SetStyle(ControlStyles.UserPaint|ControlStyles.AllPaintingInWmPaint|ControlStyles.OptimizedDoubleBuffer|ControlStyles.Selectable,true);
            SetStyle(ControlStyles.Selectable,false);TabStop=false;
        }
        protected override void WndProc(ref Message m){
            if(m.Msg==0x0084){m.Result=new IntPtr(-1);return;} // HTTRANSPARENT
            base.WndProc(ref m);
        }
        protected override void OnPaint(PaintEventArgs e){PaintRimBar(e.Graphics,Full.IsEmpty?ClientRectangle:Full,Vertical,Spot,OnPage);}
        public static void PaintRimBar(Graphics g,Rectangle r,bool Vertical,Color Spot,bool OnPage){
            if(r.Width<=0||r.Height<=0)return;
            Color orange=Color.FromArgb(255,151,43);
            Color baseColor=OnPage?Spot:orange,glow=OnPage?orange:Spot;
            // Fades into the orange on every side: along its length (long,
            // eased, full strength only at the very middle) and across its
            // width (left and right edges are pure orange too).
            int W=r.Width,H=r.Height;
            int len=Vertical?H:W,across=Vertical?W:H;
            var along=new float[len];var cross=new float[across];
            // A small ball at the middle of the bar, about as long as the bar
            // is wide, rather than a streak along its whole length.
            float radius=Math.Max(4f,Math.Min(len/2f,across*1.4f));
            float centre=(len-1)/2f;
            for(int i=0;i<len;i++){
                float d=Math.Max(0f,1f-Math.Abs(i-centre)/radius);float sm=d*d*(3-2*d);
                along[i]=sm;
            }
            for(int i=0;i<across;i++){
                // Pixel centres, so a narrow bar still reaches orange at both edges.
                // Nudged 1px toward the outer edge: centred on the orange
                // as it shows, not on the layer, which read as leaning inward.
                float x=(i+0.5f-1f)/across;
                // Only the outer third on each side fades; the middle stays solid.
                float d=Math.Max(0f,Math.Min(1f,Math.Min(x,1f-x)/0.34f));float sm=d*d*(3-2*d);
                cross[i]=sm;
            }
            using(var bar=new Bitmap(W,H,System.Drawing.Imaging.PixelFormat.Format32bppArgb)){
                var data=bar.LockBits(new Rectangle(0,0,W,H),System.Drawing.Imaging.ImageLockMode.WriteOnly,System.Drawing.Imaging.PixelFormat.Format32bppArgb);
                try{
                    var px=new int[W];
                    for(int y=0;y<H;y++){
                        for(int x=0;x<W;x++){
                            float t=Vertical?along[y]*cross[x]:along[x]*cross[y];
                            int rr=(int)(baseColor.R+(glow.R-baseColor.R)*t),gg=(int)(baseColor.G+(glow.G-baseColor.G)*t),bb=(int)(baseColor.B+(glow.B-baseColor.B)*t);
                            px[x]=unchecked((int)0xFF000000)|(rr<<16)|(gg<<8)|bb;
                        }
                        Marshal.Copy(px,0,IntPtr.Add(data.Scan0,y*data.Stride),W);
                    }
                }finally{bar.UnlockBits(data);}
                g.DrawImageUnscaled(bar,r.X,r.Y);
            }
        }
    }
    private RimBarLayer rimBarV,rimBarH;
    // The vertical bar carries on across a snapped neighbour's touching rim
    // (its left bar), at the same height, so the glow spans both bars.
    private RimBarLayer rimMirror;private ForgeWindow rimMirrorHost;
    private void ShowRimMirror(Rectangle screen,Color spot)
    {
        if(IsDisposed)return;
        int g=ResizeGripThickness;
        int top=Math.Max(g,contentHost.Top);
        Rectangle track=new Rectangle(0,top,Padding.Left>0?Padding.Left:g,Math.Max(0,RimTrackBottom(ClientSize.Height)-top));
        Rectangle full=new Rectangle(track.X,screen.Y-Top,track.Width,screen.Height);
        Rectangle r=Rectangle.Intersect(full,track);
        if(screen.IsEmpty||WindowState!=FormWindowState.Normal||r.Height<=0){if(rimMirror!=null&&rimMirror.Visible)rimMirror.Visible=false;return;}
        if(rimMirror==null){rimMirror=new RimBarLayer();rimMirror.Vertical=true;Controls.Add(rimMirror);}
        Rectangle fullLocal=new Rectangle(0,full.Y-r.Y,r.Width,full.Height);
        if(rimMirror.Full!=fullLocal){rimMirror.Full=fullLocal;rimMirror.Invalidate();}
        bool onPage=Padding.Left<=0;
        bool recolor=rimMirror.Spot!=spot||rimMirror.OnPage!=onPage;rimMirror.Spot=spot;rimMirror.OnPage=onPage;
        if(rimMirror.Bounds!=r)rimMirror.Bounds=r;else if(recolor)rimMirror.Invalidate();
        if(!rimMirror.Visible){rimMirror.Visible=true;rimMirror.BringToFront();}
        // Painted now, not at the neighbour's next paint: it lagged behind.
        rimMirror.Update();
    }
    private void UpdateRimMirror()
    {
        ForgeWindow host=null;Rectangle screen=Rectangle.Empty;
        if(rimBarShown&&rimBarV!=null&&rimBarV.Visible&&!IsDisposed){
            screen=RectangleToScreen(rimBarV.Bounds);
            Rectangle me=Bounds;
            foreach(ForgeWindow w in SnapGroup(this)){
                if(w==this||w.IsDisposed||!w.Visible)continue;
                Rectangle b=w.Bounds;
                if(Math.Abs(b.Left-me.Right)<=2&&b.Top<screen.Bottom&&b.Bottom>screen.Top){host=w;break;}
            }
        }
        if(rimMirrorHost!=null&&rimMirrorHost!=host&&!rimMirrorHost.IsDisposed)rimMirrorHost.ShowRimMirror(Rectangle.Empty,rimBarColor);
        rimMirrorHost=host;
        if(host!=null)host.ShowRimMirror(screen,rimBarColor);
    }
    private void PlaceRimBars()
    {
        if(IsDisposed)return;
        // One bar only: never carried onto a snapped neighbour's rim.
        try{PlaceRimBarsCore();}finally{if(rimMirrorHost!=null&&!rimMirrorHost.IsDisposed)rimMirrorHost.ShowRimMirror(Rectangle.Empty,rimBarColor);rimMirrorHost=null;}
    }
    private void PlaceRimBarsCore()
    {
        foreach(bool vertical in new bool[]{true,false}){
            RimBarLayer layer=vertical?rimBarV:rimBarH;
            Rectangle r=WindowState==FormWindowState.Normal?RimBarRect(vertical):Rectangle.Empty;
            if(r.Width<=0||r.Height<=0){if(layer!=null&&layer.Visible)layer.Visible=false;continue;}
            if(layer==null){
                layer=new RimBarLayer();layer.Vertical=vertical;
                Controls.Add(layer);
                if(vertical)rimBarV=layer;else rimBarH=layer;
            }
            bool onPage=vertical?Padding.Right<=0:Padding.Bottom<=0;
            bool recolor=layer.Spot!=rimBarColor||layer.OnPage!=onPage;layer.Spot=rimBarColor;layer.OnPage=onPage;
            if(layer.Bounds!=r)layer.Bounds=r;else if(recolor)layer.Invalidate();
            if(!layer.Visible){layer.Visible=true;layer.BringToFront();}
            layer.Update();
        }
    }
    // The whole bar the spotlight runs along (between the corner caps).
    private Rectangle RimBarTrack(bool vertical){return RimBarTrack(vertical,ClientSize);}
    private Rectangle RimBarTrack(bool vertical,Size client)
    {
        // Along the whole edge (the rim strip runs straight through the
        // corner caps), so the bar never stops short or jumps at a corner.
        int width=client.Width,height=client.Height,depth=ResizeGripThickness;
        // An edge without its orange bar (snapped against a neighbour) still
        // gets the scrollbar, at the bar's width just inside the edge.
        int g=ResizeGripThickness;
        if(vertical){
            int t=Padding.Right>0?Padding.Right:g;
            // Never up past the title bar or the page's own header above
            // the list.
            int top=Math.Max(depth,RimTrackTop());
            int bottom=RimTrackBottom(height);
            // Snapped to a neighbour on the right: only the stretch both rims
            // share, so the glow carried onto the neighbour is never cut.
            if(false&&client==ClientSize){
                ForgeWindow nb=RimNeighbour();
                if(nb!=null){
                    int nt=nb.Top-Top+Math.Max(g,nb.contentHost.Top),nbot=nb.Top-Top+nb.RimTrackBottom(nb.ClientSize.Height);
                    if(Math.Min(bottom,nbot)-Math.Max(top,nt)>=40){top=Math.Max(top,nt);bottom=Math.Min(bottom,nbot);}
                }
            }
            return new Rectangle(width-t,top,t,Math.Max(0,bottom-top));
        }
        // Between the chamfer triangles at the two bottom corners.
        int tb=Padding.Bottom>0?Padding.Bottom:g,cutB=ResizeGripThickness*3;
        int x0=Padding.Left+cutB,x1=width-Padding.Right-cutB;
        return new Rectangle(x0,height-tb,Math.Max(0,x1-x0),tb);
    }
    // The vertical rims stop where the chamfer triangle at the bottom of the
    // page begins; the bar never runs past it.
    private int RimTrackTop(){return contentHost==null||contentHost.IsDisposed?0:contentHost.Top+rimListTop;}
    private int RimTrackBottom(int height){return height-Padding.Bottom-ResizeGripThickness*3;}
    private ForgeWindow RimNeighbour()
    {
        Rectangle me=Bounds;
        foreach(ForgeWindow w in SnapGroup(this)){
            if(w==this||w.IsDisposed||!w.Visible||w.WindowState!=FormWindowState.Normal)continue;
            Rectangle b=w.Bounds;
            if(Math.Abs(b.Left-me.Right)<=2&&b.Top<me.Bottom&&b.Bottom>me.Top)return w;
        }
        return null;
    }
    private Rectangle RimBarRect(bool vertical){return RimBarRect(vertical,ClientSize);}
    private Rectangle RimBarRect(bool vertical,Size client)
    {
        if(!rimBarShown)return Rectangle.Empty;
        double start=vertical?rimVStart:rimHStart,len=vertical?rimVLen:rimHLen;
        if(len<=0||len>=0.97)return Rectangle.Empty;
        Rectangle track=RimBarTrack(vertical,client);if(track.IsEmpty)return Rectangle.Empty;
        int span=vertical?track.Height:track.Width;
        // Dark core about a third of a normal thumb; the soft fade runs on
        // well past it at both ends.
        int size=Math.Max(26,(int)Math.Round(len*span*0.52));
        int at=(int)Math.Round(start/Math.Max(1e-6,1-len)*(span-size));
        at=Math.Max(0,Math.Min(span-size,at));
        // A little extra each side for the soft ends.
        return vertical?new Rectangle(track.X,track.Y+at,track.Width,size):new Rectangle(track.X+at,track.Y,size,track.Height);
    }
    protected override void OnPaint(PaintEventArgs e)
    {
        // Snap nodes and the continuous resize frame are painted elsewhere.
        base.OnPaint(e);
    }
    private static void PaintResizeFrameCorner(Graphics graphics,int width,int height,
        int depth,int thickness,bool left,bool top,Brush orange)
    {
        float outerX=left?0:width,outerY=top?0:height;
        float inwardX=left?1f:-1f,inwardY=top?1f:-1f;
        PointF[] cap=new PointF[]{
            new PointF(outerX,outerY),
            new PointF(outerX+inwardX*depth,outerY),
            new PointF(outerX+inwardX*depth,outerY+inwardY*thickness),
            new PointF(outerX+inwardX*thickness,outerY+inwardY*depth),
            new PointF(outerX,outerY+inwardY*depth)
        };
        graphics.FillPolygon(orange,cap);
    }
    // Fixed-size corner overlays avoid changing the WebView host's native
    // window region on every resize, which exposes the desktop between frames.
    // They are children of the Form, not of the content host: WebView2's
    // native browser windows repaint late while resizing and sit above any
    // sibling inside the host, so triangles parented there were covered and
    // flashed. As Form children they always composite above the browser.
    private void InitializeBottomCornerFills()
    {
        int cut=ResizeGripThickness*3;
        bottomLeftCorner=CreateBottomCornerFill(cut,true);
        bottomRightCorner=CreateBottomCornerFill(cut,false);
        Controls.Add(bottomLeftCorner);Controls.Add(bottomRightCorner);
        // Controls.Add places a control behind its siblings; the corners must
        // composite above the content host or the WebView simply covers them
        // and the orange chamfer disappears.
        bottomLeftCorner.BringToFront();bottomRightCorner.BringToFront();
        UpdateBottomCornerFills();
    }
    private static Panel CreateBottomCornerFill(int cut,bool left)
    {
        Panel corner=new Panel();corner.BackColor=FrameBarColor;
        corner.Enabled=false;corner.Size=new Size(cut,cut);
        using(var path=new System.Drawing.Drawing2D.GraphicsPath()){
            path.AddPolygon(left?new Point[]{new Point(0,0),new Point(0,cut),new Point(cut,cut)}:
                new Point[]{new Point(cut,0),new Point(cut,cut),new Point(0,cut)});
            corner.Region=new Region(path);
        }
        return corner;
    }
    // The toolbar's outer bottom-left corner is cut on the same diagonal as
    // the inner chamfer, the orange frame running along it at its own width.
    // Size of the cut (its legs), 0 when not cut.
    public int OuterCornerCut{get{
        if(!IsToolbarWindow(LayoutId)||bottomLeftCorner==null)return 0;
        int pl=Padding.Left,pb=Padding.Bottom,cut=bottomLeftCorner.Height;
        return Math.Max(0,cut+pl+pb-(int)Math.Round(Math.Max(pl,pb)*1.4142));
    }}
    private int outerCutApplied=-1;private Size outerCutSize;
    // While a shrink of the left or bottom edge wipes, the real window keeps
    // a square corner: its corner is inside the orange outline then, and
    // the overlay cuts the outline's own corner, which slides smoothly onto
    // the window's. The cut comes back on the last frame, where both agree.
    private bool cornerCutSuspended;private int cornerCutLeg;
    // A snapped neighbour with a cut corner (the toolbar) resized along with
    // this window gets the same corner handling as the window being resized:
    // fw<0 at the start (once it is at its new size, still hidden under its
    // picture), 0..1 following the wipe, >=1 back to normal.
    private void PeerCornerCuts(double fw)
    {
        if(!PictureFreeRelease)return;
        // Cut kept throughout, as when growing; at the start the corner is
        // painted at once at the new size (frame orange and the chamfer), so
        // nothing unpainted shows there before the wipe.
        if(fw<1){
            if(fw<0)foreach(ResizeLayer layer in resizeGroupLayers){
                ForgeWindow p=layer.Owner;
                if(p!=null&&p!=this&&!p.IsDisposed&&p.OuterCornerCut>0){p.UpdateBottomCornerFills();p.PaintCornerNow();}
            }
            return;
        }
        foreach(ResizeLayer layer in resizeGroupLayers){
            ForgeWindow p=layer.Owner;
            if(p==null||p==this||p.IsDisposed||p.OuterCornerCut<=0)continue;
            if(fw>=1){if(p.cornerCutSuspended)p.SuspendCornerCut(false);continue;}
            Rectangle was=layer.StartBounds.IsEmpty?layer.OldBounds:layer.StartBounds,nb=p.Bounds;
            if(was.IsEmpty)continue;
            if(fw<0){
                int dl=Math.Max(0,nb.Left-was.Left),db=Math.Max(0,was.Bottom-nb.Bottom);
                if(dl+db>0){
                    p.cornerCutSuspended=true;p.outerCutApplied=-1;
                    p.cornerCutLeg=Math.Max(0,p.OuterCornerCut-(dl+db));
                    p.ApplyOuterCornerCut(p.Width,p.Height);
                }
                p.PaintCornerNow();
            }else if(p.cornerCutSuspended){
                double sw=fw*fw*(3-2*fw);
                int keepL=was.X<nb.X?(int)Math.Round((nb.X-was.X)*(1-sw)):0;
                int keepB=was.Bottom>nb.Bottom?(int)Math.Round((was.Bottom-nb.Bottom)*(1-sw)):0;
                p.FollowCornerCut(keepL+keepB);
            }
        }
    }
    private void SuspendCornerCut(bool on)
    {
        if(cornerCutSuspended==on)return;
        cornerCutSuspended=on;cornerCutLeg=0;outerCutApplied=-1;
        ApplyOuterCornerCut(Width,Height);
        if(on)PaintCornerNow();
    }
    // The corner that was cut away was never painted: paint it right now
    // (frame orange and the inner chamfer), so it never shows stale pixels.
    private void PaintCornerNow()
    {
        if(IsDisposed||!IsHandleCreated)return;
        int r=OuterCornerCut+ResizeGripThickness*2;
        Invalidate(new Rectangle(0,ClientSize.Height-r,r,r),true);
        Update();
    }
    // During the wipe the outline's cut slides onto the window: where its
    // diagonal crosses the window, the window's own corner is cut to match
    // (the overlay cannot cut what is underneath it).
    private void FollowCornerCut(int keep)
    {
        if(!cornerCutSuspended)return;
        int leg=Math.Max(0,OuterCornerCut-keep);
        if(leg==cornerCutLeg)return;
        cornerCutLeg=leg;
        ApplyOuterCornerCut(Width,Height);
    }
    [DllImport("user32.dll")]private static extern int SetWindowRgn(IntPtr hWnd,IntPtr hRgn,bool redraw);
    [DllImport("gdi32.dll")]private static extern IntPtr CreatePolygonRgn(Point[] points,int count,int fillMode);
    private void UpdateOuterCornerCut()
    {
        if(IsDisposed||!IsHandleCreated)return;
        ApplyOuterCornerCut(Width,Height);
    }
    private void ApplyOuterCornerCut(int W,int H)
    {
        if(IsDisposed||!IsHandleCreated)return;
        int L=WindowState!=FormWindowState.Normal?0:cornerCutSuspended?Math.Min(cornerCutLeg,OuterCornerCut):OuterCornerCut;
        Size size=new Size(W,H);
        if(L==outerCutApplied&&(L<=0||size==outerCutSize))return;
        int wasCut=outerCutApplied;
        outerCutApplied=L;outerCutSize=size;
        // Uncovering part of the corner (the cut got smaller): that part was
        // never painted while cut away, so paint it now, or it shows the
        // page background for a moment.
        if(wasCut>L){
            int r=wasCut+2;
            BeginInvoke(new Action(()=>{if(!IsDisposed){Invalidate(new Rectangle(0,Height-r,r,r),true);Update();}}));
        }
        // No redraw: the window paints itself; a forced redraw flashed.
        if(L<=0){SetWindowRgn(Handle,IntPtr.Zero,false);return;}
        IntPtr rgn=CreatePolygonRgn(new Point[]{new Point(0,0),new Point(W,0),new Point(W,H),new Point(L,H),new Point(0,H-L)},5,2);
        if(rgn!=IntPtr.Zero&&SetWindowRgn(Handle,rgn,false)==0)DeleteObject(rgn);
    }
    private void UpdateBottomCornerFills()
    {
        if(bottomLeftCorner==null||bottomRightCorner==null||contentHost.IsDisposed)return;
        // Track the content host's bottom corners in Form coordinates. The
        // triangles cover the host's square corners with the same orange
        // chamfer the clipped region used to show.
        int cut=bottomLeftCorner.Height;
        int y=contentHost.Top+Math.Max(0,contentHost.Height-cut);
        bottomLeftCorner.Location=new Point(contentHost.Left,y);
        bottomRightCorner.Location=new Point(
            contentHost.Left+Math.Max(0,contentHost.Width-bottomRightCorner.Width),y);
        UpdateOuterCornerCut();
    }
    private void SaveDownload(object sender, CoreWebView2DownloadStartingEventArgs args)
    {
        var deferral=args.GetDeferral(); args.Handled=true;
        BeginInvoke(new Action(delegate{
            try {
                string name=Path.GetFileName(args.ResultFilePath);
                if(String.IsNullOrWhiteSpace(name))name="Forge_Export.bin";
                string ext=Path.GetExtension(name).ToLowerInvariant();
                string kind=(ext==".json"||ext==".propsprofile"||ext==".ffmotion")?"Projects":(ext==".cak"||ext==".zip")?"Archives":(ext==".jsfb"||ext==".adefs"||ext==".clip"||ext==".clips")?"Sources":"Reports";
                string folder=Path.Combine(forgeRoot,"Exports",kind);Directory.CreateDirectory(folder);
                string target=Path.Combine(folder,name);
                if(File.Exists(target))target=Path.Combine(folder,Path.GetFileNameWithoutExtension(name)+"_"+Guid.NewGuid().ToString("N").Substring(0,8)+ext);
                args.ResultFilePath=target;
            } catch(Exception ex) { TraceError("Download export path failed",ex); args.Cancel=true; MessageBox.Show(this,"The export could not be saved. Check the Exports folder and the diagnostic log.","Export could not be saved"); }
            finally {deferral.Complete();}
        }));
    }
    private static async Task<bool> ConfirmToolbarGroupClose(ForgeWindow initiator,ForgeWindow[] windows)
    {
        bool unsaved=false,inspectionFailed=false;
        foreach(ForgeWindow window in windows){
            if(!window.initialized||window.view.CoreWebView2==null)continue;
            try{
                string busy=await window.view.CoreWebView2.ExecuteScriptAsync(
                    "window.forgeClipExportBusy === true || window.forgeMoveBuildBusy === true || window.forgeGuidedSaving === true || window.forgeImportSaving === true");
                if(busy=="true"){
                    MessageBox.Show(initiator,"A workshop in this toolbar group is still exporting, building or installing. Finish that operation before closing the group.",
                        "Operation in progress",MessageBoxButtons.OK,MessageBoxIcon.Warning);
                    return false;
                }
                string dirty=await window.view.CoreWebView2.ExecuteScriptAsync(
                    "!!((typeof state !== 'undefined' && (state.status?.changed || state.dirty)) || (typeof forgeHasUnsaved === 'function' && forgeHasUnsaved()))");
                if(dirty=="true")unsaved=true;
            }catch(Exception error){inspectionFailed=true;Trace("Unable to check toolbar group window before close: "+error.Message);}
        }
        if(!unsaved&&!inspectionFailed)return true;
        string warning=inspectionFailed
            ? "Forge could not verify every workshop in this toolbar group for unsaved changes. Close the group anyway?"
            : "One or more workshops in this toolbar group have unsaved changes. Close the group and discard them?";
        return MessageBox.Show(initiator,warning+"\n\nSelect No to return to the group and save first.",
            "Unsaved Forge changes",MessageBoxButtons.YesNo,MessageBoxIcon.Warning,
            MessageBoxDefaultButton.Button2)==DialogResult.Yes;
    }
    private static async Task RequestCloseToolbarGroup(ForgeWindow toolbar)
    {
        ForgeWindow[] windows=SnapGroup(toolbar).Where(window=>window!=null&&!window.IsDisposed).ToArray();
        if(!await ConfirmToolbarGroupClose(toolbar,windows))return;
        PersistWindowLayout();
        foreach(ForgeWindow window in windows){
            window.allowClose=true;
            if(window.initialized&&window.view.CoreWebView2!=null){
                try{await window.view.CoreWebView2.ExecuteScriptAsync("window.forgeClosingWithoutSave=true");}
                catch(Exception error){Trace("Toolbar-group close notification unavailable: "+error.Message);}
            }
        }
        foreach(ForgeWindow window in windows)if(!window.IsDisposed)window.Close();
    }
    // Closing the global Tools toolbar is equivalent to Exit Forge. Inspect
    // all editors, not just the toolbar, before discarding any unsaved work.
    private static async Task RequestCompleteExit(ForgeWindow initiator)
    {
        var windows=AllForgeWindows().Where(w=>w!=null&&!w.IsDisposed).ToArray();
        bool unsaved=false, inspectionFailed=false;
        foreach(ForgeWindow window in windows){
            if(!window.initialized||window.view.CoreWebView2==null)continue;
            try{
                string busy=await window.view.CoreWebView2.ExecuteScriptAsync(
                    "window.forgeClipExportBusy === true || window.forgeMoveBuildBusy === true || window.forgeGuidedSaving === true || window.forgeImportSaving === true");
                if(busy=="true"){
                    MessageBox.Show(initiator,"A Forge editor is still exporting, building or installing. Finish that operation before exiting.",
                        "Operation in progress",MessageBoxButtons.OK,MessageBoxIcon.Warning);
                    return;
                }
                string dirty=await window.view.CoreWebView2.ExecuteScriptAsync(
                    "!!((typeof state !== 'undefined' && (state.status?.changed || state.dirty)) || (typeof forgeHasUnsaved === 'function' && forgeHasUnsaved()))");
                if(dirty=="true")unsaved=true;
            }catch(Exception error){inspectionFailed=true;Trace("Unable to check window before exit: "+error.Message);}
        }
        if(unsaved||inspectionFailed){
            string warning=inspectionFailed
                ? "Forge could not verify every editor for unsaved changes. Close all windows anyway?"
                : "One or more Forge editors have unsaved changes. Close Forge and discard those changes?";
            var choice=MessageBox.Show(initiator,
                warning+"\n\nSelect No to return to your editors and save first.",
                "Unsaved Forge changes",MessageBoxButtons.YesNo,MessageBoxIcon.Warning,MessageBoxDefaultButton.Button2);
            if(choice!=DialogResult.Yes)return;
        }
        // A verified shutdown must never re-enter independent editor prompts
        // as Application.Exit sends FormClosing to every open Form.
        PersistWindowLayout();
        foreach(ForgeWindow window in windows){
            if(window.IsDisposed)continue;
            window.allowClose=true;
            if(window.initialized&&window.view.CoreWebView2!=null){
                try{await window.view.CoreWebView2.ExecuteScriptAsync("window.forgeClosingWithoutSave=true");}
                catch(Exception error){Trace("Exit notification unavailable: "+error.Message);}
            }
        }
        exitingAllWindows=true;
        Application.Exit();
    }
    private async void CheckClose(object sender, FormClosingEventArgs args)
    {
        if(IsToolbarWindow(workshopKey)&&workshopKey!="sidebar-main"&&!allowClose&&
           !exitingAllWindows&&args.CloseReason==CloseReason.UserClosing){
            args.Cancel=true;
            if(checkingClose)return;
            checkingClose=true;
            try{await RequestCloseToolbarGroup(this);}
            catch(Exception error){TraceError("Close toolbar group failed",error);MessageBox.Show(this,error.Message,"Freedom Forge",MessageBoxButtons.OK,MessageBoxIcon.Error);}
            finally{checkingClose=false;}
            return;
        }
        // The user is closing the one global Tools toolbar, not an individual
        // workshop. Cancel the first close while all other windows are checked.
        if(workshopKey=="sidebar-main"&&!exitingAllWindows&&args.CloseReason==CloseReason.UserClosing){
            args.Cancel=true;
            if(checkingClose)return;
            checkingClose=true;
            try{await RequestCompleteExit(this);}
            catch(Exception error){TraceError("Exit Forge failed",error);MessageBox.Show(this,error.Message,"Freedom Forge",MessageBoxButtons.OK,MessageBoxIcon.Error);}
            finally{checkingClose=false;}
            return;
        }
        if(exitingAllWindows)return;
        // Application.Run(mainWindow) ties the process lifetime to the hidden
        // desktop host. Closing it while an independent workshop is open must
        // never terminate all the other windows. Hide it until the last child
        // closes instead; the child-close handler restores the main launcher.
        if(this==mainWindow && !allowClose && initialized &&
            workshops.Values.Any(w=>w!=null && !w.IsDisposed && w!=this)){
            args.Cancel=true;
            PersistWindowLayout();
            workspaceExplicitlyOpened=false;
            Opacity=0;
            ShowInTaskbar=false;
            Hide();
            return;
        }
        if(allowClose||!initialized){PersistWindowLayout();return;}
        args.Cancel=true; if(checkingClose)return;
        // Closing a Forge window must not require closing other independent
        // workshops first. A real unsaved-edit or export guard still applies.
        checkingClose=true;
        bool unsaved=false;
        try {
            string exporting=await view.CoreWebView2.ExecuteScriptAsync("window.forgeClipExportBusy === true || window.forgeMoveBuildBusy === true || window.forgeGuidedSaving === true || window.forgeImportSaving === true");
            if(exporting=="true") {
                MessageBox.Show(this,"A clip export or move installation is running. Do not close Forge until it finishes. Progress is shown in the top bar.","Operation in progress",MessageBoxButtons.OK,MessageBoxIcon.Warning);
                checkingClose=false;return;
            }
            string result=await view.CoreWebView2.ExecuteScriptAsync("!!(typeof state !== 'undefined' && (state.status?.changed || state.dirty) || typeof forgeHasUnsaved === 'function' && forgeHasUnsaved())");
            unsaved=result=="true";
        } catch {}
        try {
            if(!unsaved){PersistWindowLayout();allowClose=true;Close();}
            else using(var dialog=new Form()) {
                dialog.Text="Save changes?";dialog.ClientSize=new Size(520,150);
                dialog.StartPosition=FormStartPosition.CenterParent;dialog.FormBorderStyle=FormBorderStyle.FixedDialog;
                dialog.MinimizeBox=false;dialog.MaximizeBox=false;
                var message=new Label();message.Text="You have unsaved changes. Save keeps Forge open so you can review and save your edits. Discard closes without saving.";
                message.SetBounds(20,18,480,52);dialog.Controls.Add(message);
                var save=new Button();save.Text="Save changes";save.SetBounds(20,95,140,32);save.DialogResult=DialogResult.Yes;
                var discard=new Button();discard.Text="Discard changes";discard.SetBounds(175,95,155,32);discard.DialogResult=DialogResult.No;
                var cancel=new Button();cancel.Text="Cancel";cancel.SetBounds(345,95,150,32);cancel.DialogResult=DialogResult.Cancel;
                dialog.Controls.AddRange(new Control[]{save,discard,cancel});dialog.AcceptButton=cancel;dialog.CancelButton=cancel;
                var answer=dialog.ShowDialog(this);
                if(answer==DialogResult.No){
                    await view.CoreWebView2.ExecuteScriptAsync("window.forgeClosingWithoutSave=true");
                    PersistWindowLayout();allowClose=true;Close();
                }else if(answer==DialogResult.Yes){
                    await view.CoreWebView2.ExecuteScriptAsync("forgeReviewSaveChanges()");
                }
            }
        }catch(Exception error){MessageBox.Show(this,error.Message,"Freedom Forge",MessageBoxButtons.OK,MessageBoxIcon.Error);}
        finally{checkingClose=false;}
    }
}
