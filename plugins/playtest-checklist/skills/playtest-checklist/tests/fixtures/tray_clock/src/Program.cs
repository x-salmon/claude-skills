using System.Runtime.Serialization;
class Program
{
    const string File = "clock-settings.json";
    [DataMember(Name = "showSeconds")] public bool ShowSeconds { get; set; }
    void Build()
    {
        var item = new MenuItem { Header = "Snooze" };
        var quit = new ToolStripMenuItem("Quit clock");
        MessageBox.Show("Clock could not save its settings.", "TrayClock");
    }
}
