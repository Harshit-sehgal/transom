// A visible text edit and two distinct rendered states. Build twice with Wine Mono.
using System;
#if WPF
using System.Windows;
using System.Windows.Controls;
using System.Windows.Input;
using System.Windows.Media;
#else
using System.Drawing;
using System.Windows.Forms;
#endif

class FrameworkProbe
{
    [STAThread]
    static int Main()
    {
        bool matched = false;
#if WPF
        var application = new Application();
        var input = new TextBox { Height = 42, VerticalAlignment = VerticalAlignment.Top };
        var window = new Window {
            Title = "Transom WPF", Width = 720, Height = 500,
            Background = new SolidColorBrush(Color.FromRgb(25, 165, 143)), Content = input
        };
        // The first frame can be visible before WPF dispatches focus events.
        // Publish readiness through the real window title, including focus loss.
        input.GotKeyboardFocus += delegate { window.Title = "Transom WPF ready"; };
        input.LostKeyboardFocus += delegate { window.Title = "Transom WPF"; };
        window.Activated += delegate { input.Focus(); };
        window.ContentRendered += delegate { window.Activate(); input.Focus(); };
        input.TextChanged += delegate {
            if (input.Text != "transom42") return;
            window.Background = new SolidColorBrush(Color.FromRgb(191, 70, 64));
        };
        input.KeyUp += (sender, args) => {
            if (args.Key != Key.Escape) return;
            matched = input.Text == "transom42";
            window.Close();
        };
        application.Run(window);
#else
        Application.EnableVisualStyles();
        var input = new TextBox { Dock = DockStyle.Top };
        var window = new Form {
            Text = "Transom WinForms", Width = 720, Height = 500,
            BackColor = Color.FromArgb(25, 165, 143)
        };
        window.Controls.Add(input);
        window.Shown += delegate { window.Activate(); input.Focus(); };
        input.TextChanged += delegate {
            if (input.Text == "transom42") window.BackColor = Color.FromArgb(191, 70, 64);
        };
        input.KeyUp += (sender, args) => {
            if (args.KeyCode != Keys.Escape) return;
            matched = input.Text == "transom42";
            window.Close();
        };
        Application.Run(window);
#endif
        return matched ? 0 : 1;
    }
}
