using System.Runtime.InteropServices;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Media;
using Drawing = System.Drawing;

namespace Pureline;

/// <summary>A circle with one sign. Colour is never the only difference between states.</summary>
public static partial class StatusMark
{
    static string Glyph(Mark mark) => mark switch
    {
        Mark.On => "\uE73E", Mark.Wait => "\uE712", Mark.Attention => "\uE783", Mark.Off => "\uE7E8", _ => "\uE710",
    };

    public static FrameworkElement Create(Mark mark, double size)
    {
        var strong = mark == Mark.On;
        var color = mark == Mark.Attention ? Look.Attention : mark is Mark.On or Mark.Plus ? Look.Accent : Look.Quiet;
        return new Border
        {
            Width = size, Height = size, CornerRadius = new(size / 2), HorizontalAlignment = HorizontalAlignment.Left,
            Background = Look.Brush(strong ? color : Color.FromArgb(0x24, color.R, color.G, color.B)),
            Child = new TextBlock
            {
                Text = Glyph(mark), FontFamily = new("Segoe Fluent Icons, Segoe MDL2 Assets"), FontSize = size * 0.42,
                Foreground = Look.Brush(strong ? Look.OnAccent : color), FlowDirection = FlowDirection.LeftToRight,
                HorizontalAlignment = HorizontalAlignment.Center, VerticalAlignment = VerticalAlignment.Center,
            },
        };
    }

    public static Drawing.Icon TrayIcon(Mark mark)
    {
        using var bitmap = new Drawing.Bitmap(32, 32);
        using (var canvas = Drawing.Graphics.FromImage(bitmap))
        {
            canvas.SmoothingMode = Drawing.Drawing2D.SmoothingMode.AntiAlias;
            canvas.TextRenderingHint = Drawing.Text.TextRenderingHint.AntiAlias;
            var color = mark switch { Mark.On => Drawing.Color.FromArgb(0x2F, 0x8F, 0x73), Mark.Attention => Drawing.Color.FromArgb(0xD0, 0x82, 0x1A), _ => Drawing.Color.FromArgb(0x7A, 0x82, 0x7E) };
            using var fill = new Drawing.SolidBrush(color);
            canvas.FillEllipse(fill, 1, 1, 30, 30);
            using var font = new Drawing.Font("Segoe Fluent Icons", 17, Drawing.GraphicsUnit.Pixel);
            using var center = new Drawing.StringFormat { Alignment = Drawing.StringAlignment.Center, LineAlignment = Drawing.StringAlignment.Center };
            canvas.DrawString(Glyph(mark), font, Drawing.Brushes.White, new Drawing.RectangleF(0, 1, 33, 32), center);
        }
        var handle = bitmap.GetHicon();
        try { return (Drawing.Icon)Drawing.Icon.FromHandle(handle).Clone(); } finally { DestroyIcon(handle); }
    }

    [LibraryImport("user32.dll")]
    [return: MarshalAs(UnmanagedType.Bool)]
    private static partial bool DestroyIcon(nint icon);
}
