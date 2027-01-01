using LibProsperoPkg;
using LibProsperoPkg.Content;
using LibProsperoPkg.PKG;

const string ContentId = "IV9999-LAPY51235_00-WEBKITAUTOLOAD02";
const string TitleId = "LAPY51235";
const string Passcode = "00000000000000000000000000000000";

if (args.Length != 2)
{
    Console.Error.WriteLine("Usage: WebKitAutoLoaderPkgBuilder <staged-app-folder> <output.pkg>");
    return 2;
}

string source = Path.GetFullPath(args[0]);
string output = Path.GetFullPath(args[1]);
if (!Directory.Exists(source))
{
    Console.Error.WriteLine($"Source folder not found: {source}");
    return 1;
}
if (!File.Exists(Path.Combine(source, "eboot.bin")))
{
    Console.Error.WriteLine("Source folder has no eboot.bin.");
    return 1;
}
Directory.CreateDirectory(Path.GetDirectoryName(output)!);

var options = new ProsperoBuildOptions
{
    Mode = ProsperoPackageMode.Application,
    OutputFormat = ProsperoOutputFormat.DebugImage,
    SourceFolder = source,
    OutputPath = output,
    ContentId = ContentId,
    Passcode = Passcode,
    Title = "WebKit Auto Loader",
    TitleId = TitleId,
    Version = "01.00",
    Compress = true,
};

try
{
    ProsperoBuildResult result = ProsperoPackageBuilder.Build(options, Console.WriteLine);
    Console.WriteLine($"PKG: {result.OutputPath} ({new FileInfo(result.OutputPath).Length:N0} bytes)");
    foreach (string warning in result.Warnings)
        Console.WriteLine($"Warning: {warning}");

    ProsperoAcceptanceReport validation = ProsperoPkgValidator.Validate(result.OutputPath, ContentId);
    Console.WriteLine("Validation:");
    foreach (ProsperoAcceptanceCheck check in validation.Checks)
        Console.WriteLine($"  [{check.Status}] {check.Name}: {check.Detail}");
    Console.WriteLine($"  Accepted: {validation.Accepted}");

    ProsperoAcceptanceReport checksums = ProsperoPkgValidator.VerifyChecksums(result.OutputPath);
    Console.WriteLine("Checksums:");
    foreach (ProsperoAcceptanceCheck check in checksums.Checks)
        Console.WriteLine($"  [{check.Status}] {check.Name}: {check.Detail}");
    Console.WriteLine($"  Accepted: {checksums.Accepted}");

    using ProsperoPackageReader reader = ProsperoPackageReader.Open(
        result.OutputPath, ProsperoExtractionKey.FromPasscode(ContentId, Passcode));
    ProsperoLaunchReadinessReport ready = ProsperoLaunchReadiness.InspectPackage(reader);
    Console.WriteLine("Launch readiness:");
    Console.WriteLine($"  IsLaunchReady: {ready.IsLaunchReady}");
    Console.WriteLine($"  HasEboot: {ready.HasEboot}");
    Console.WriteLine($"  HasParamJson: {ready.HasParamJson}");
    Console.WriteLine($"  HasParamSfo: {ready.HasParamSfo}");
    Console.WriteLine($"  RequiresDebugConsole: {ready.RequiresDebugConsole}");
    foreach (ModuleLaunchReadiness module in ready.Modules)
        Console.WriteLine($"  Module {module.Path}: {module.Kind}, authority=0x{module.AuthorityId:X16}, debug={module.WillRunOnDebugConsole}, {module.Note}");
    foreach (string issue in ready.Issues)
        Console.WriteLine($"  Issue: {issue}");

    bool ok = validation.Accepted && checksums.Accepted && ready.IsLaunchReady;
    Console.WriteLine(ok ? "RESULT: PASS" : "RESULT: FAIL");
    return ok ? 0 : 1;
}
catch (Exception error)
{
    Console.Error.WriteLine($"PKG build failed: {error}");
    return 1;
}
