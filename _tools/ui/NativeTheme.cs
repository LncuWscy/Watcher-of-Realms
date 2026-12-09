using System;
using System.Collections.Generic;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.IO;
using System.Windows.Forms;

namespace WorUi
{
    public static class Palette
    {
        private static readonly Dictionary<string, Color> Colors = new Dictionary<string, Color>();
        public static string AssetRoot = "";
        public static void Set(string name, string color) { Colors[name] = ColorTranslator.FromHtml(color); }
        public static Color Get(string name)
        {
            Color value;
            return Colors.TryGetValue(name, out value) ? value : Color.FromArgb(32, 38, 39);
        }
        public static Image Icon(string name)
        {
            string path = Path.Combine(AssetRoot, name + ".png");
            return File.Exists(path) ? Image.FromFile(path) : null;
        }
    }

    public class BrandHeader : Control
    {
        public string BrandTitle = "";
        public string BrandSubtitle = "";
        private Image artwork;
        public BrandHeader()
        {
            SetStyle(ControlStyles.UserPaint | ControlStyles.AllPaintingInWmPaint |
                     ControlStyles.OptimizedDoubleBuffer | ControlStyles.ResizeRedraw, true);
            TabStop = false;
            string path = Path.Combine(Palette.AssetRoot, "realm-art.jpg");
            if (File.Exists(path)) artwork = Image.FromFile(path);
        }
        protected override void OnPaint(PaintEventArgs e)
        {
            Graphics g = e.Graphics;
            g.Clear(Palette.Get("bar"));
            if (artwork != null)
            {
                float scale = Math.Max((float)Width / artwork.Width, (float)Height / artwork.Height);
                float height = artwork.Height * scale;
                g.InterpolationMode = InterpolationMode.HighQualityBicubic;
                g.DrawImage(artwork, Width - artwork.Width * scale, (Height - height) * 0.33f,
                    artwork.Width * scale, height);
            }
            using (Pen line = new Pen(Palette.Get("gold")))
                g.DrawLine(line, 0, Height - 1, Width, Height - 1);
            float dpi = 1f;
            using (Brush stripe = new SolidBrush(Palette.Get("accent")))
                g.FillRectangle(stripe, 28 * dpi, 36 * dpi, 3 * dpi, 42 * dpi);
            using (Font title = new Font("Microsoft YaHei UI", 29, FontStyle.Bold, GraphicsUnit.Pixel))
                TextRenderer.DrawText(g, BrandTitle, title,
                    new Rectangle((int)(44*dpi), (int)(29*dpi), Width-(int)(70*dpi), (int)(43*dpi)),
                    Palette.Get("text"), TextFormatFlags.NoPadding | TextFormatFlags.EndEllipsis);
            using (Font subtitle = new Font("Microsoft YaHei UI", 12, FontStyle.Regular, GraphicsUnit.Pixel))
                TextRenderer.DrawText(g, BrandSubtitle, subtitle,
                    new Rectangle((int)(45*dpi), (int)(80*dpi), Width-(int)(70*dpi), (int)(23*dpi)),
                    Palette.Get("muted"), TextFormatFlags.NoPadding | TextFormatFlags.EndEllipsis);
        }
        protected override void Dispose(bool disposing)
        {
            if (disposing && artwork != null) artwork.Dispose();
            base.Dispose(disposing);
        }
    }

    public class ToolButton : Button
    {
        public bool Accent { get; set; }
        public string IconName { get; set; }
        public bool Quiet { get; set; }
        private bool hover;
        private bool down;
        private string loadedIcon;
        private Image icon;
        public ToolButton()
        {
            SetStyle(ControlStyles.UserPaint | ControlStyles.AllPaintingInWmPaint |
                     ControlStyles.OptimizedDoubleBuffer | ControlStyles.ResizeRedraw, true);
            FlatStyle = FlatStyle.Flat;
            FlatAppearance.BorderSize = 0;
            Font = new Font("Microsoft YaHei UI", 13, FontStyle.Regular, GraphicsUnit.Pixel);
            Cursor = Cursors.Hand;
        }
        protected override void OnMouseEnter(EventArgs e) { hover=true; Invalidate(); base.OnMouseEnter(e); }
        protected override void OnMouseLeave(EventArgs e) { hover=false; down=false; Invalidate(); base.OnMouseLeave(e); }
        protected override void OnMouseDown(MouseEventArgs e) { down=true; Invalidate(); base.OnMouseDown(e); }
        protected override void OnMouseUp(MouseEventArgs e) { down=false; Invalidate(); base.OnMouseUp(e); }
        protected override void OnPaint(PaintEventArgs e)
        {
            Graphics g=e.Graphics;
            g.SmoothingMode=SmoothingMode.AntiAlias;
            Color fill = Quiet ? Palette.Get("bar") : Palette.Get("surface");
            if (Enabled && hover) fill=Palette.Get("surfaceHover");
            if (Accent && Enabled) fill=Palette.Get(hover && !down ? "accentHover" : "accent");
            using (Brush brush=new SolidBrush(fill)) g.FillRectangle(brush,ClientRectangle);
            if (!Quiet)
                using (Pen border=new Pen(Accent && Enabled ? fill : Palette.Get("border")))
                    g.DrawRectangle(border,0,0,Width-1,Height-1);
            Color text=Enabled ? (Accent ? Palette.Get("bar") : Palette.Get("text")) : Palette.Get("muted");
            if (loadedIcon != IconName)
            {
                if (icon != null) icon.Dispose();
                icon=String.IsNullOrEmpty(IconName) ? null : Palette.Icon(IconName);
                loadedIcon=IconName;
            }
            float dpi=1f;
            int iconSize=(int)(17*dpi);
            int gap=(int)(9*dpi);
            Size label=TextRenderer.MeasureText(g,Text,Font,Size.Empty,TextFormatFlags.NoPadding);
            int groupWidth=String.IsNullOrEmpty(Text) ? 0 : label.Width;
            if (icon!=null) groupWidth+=iconSize+(groupWidth>0 ? gap : 0);
            int x=(Width-groupWidth)/2;
            if (icon!=null)
            {
                if (Accent && Enabled)
                {
                    using (System.Drawing.Imaging.ImageAttributes attrs=new System.Drawing.Imaging.ImageAttributes())
                    {
                        float r=text.R/255f,green=text.G/255f,b=text.B/255f;
                        attrs.SetColorMatrix(new System.Drawing.Imaging.ColorMatrix(new float[][] {
                            new float[]{0,0,0,0,0},new float[]{0,0,0,0,0},new float[]{0,0,0,0,0},
                            new float[]{0,0,0,Enabled?1:0.4f,0},new float[]{r,green,b,0,1}}));
                        g.DrawImage(icon,new Rectangle(x,(Height-iconSize)/2,iconSize,iconSize),0,0,icon.Width,icon.Height,GraphicsUnit.Pixel,attrs);
                    }
                }
                else g.DrawImage(icon,x,(Height-iconSize)/2,iconSize,iconSize);
                x+=iconSize+gap;
            }
            if (!String.IsNullOrEmpty(Text))
                TextRenderer.DrawText(g,Text,Font,new Rectangle(x,0,Width-x,Height),text,
                    TextFormatFlags.VerticalCenter | TextFormatFlags.NoPadding | TextFormatFlags.EndEllipsis);
            if (Focused && ShowFocusCues)
                ControlPaint.DrawFocusRectangle(g,Rectangle.Inflate(ClientRectangle,-4,-4),text,fill);
        }
        protected override void Dispose(bool disposing)
        {
            if (disposing && icon!=null) icon.Dispose();
            base.Dispose(disposing);
        }
    }
}
