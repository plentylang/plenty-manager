// Loaded by the Windows qualification workflow after the manager has run.
using System;
using System.Collections.Generic;
using System.Net.Security;
using System.Net.Sockets;
using System.Runtime.InteropServices;
using System.Security.Cryptography.X509Certificates;

public static class ReleaseServerTrust
{
    [DllImport("crypt32.dll", SetLastError = true)]
    private static extern bool CertGetValidUsages(uint count, ref IntPtr certificates,
        out int usageCount, IntPtr usages, ref uint bytes);

    private static string ValidUses(X509Certificate2 certificate)
    {
        var handle = certificate.Handle;
        uint bytes = 0;
        int count;
        if (!CertGetValidUsages(1, ref handle, out count, IntPtr.Zero, ref bytes))
            return "usage lookup failed: " + Marshal.GetLastWin32Error();
        if (count == -1) return "all usages";
        if (bytes == 0) return "no usages";
        var buffer = Marshal.AllocHGlobal(checked((int)bytes));
        try
        {
            if (!CertGetValidUsages(1, ref handle, out count, buffer, ref bytes))
                return "usage lookup failed: " + Marshal.GetLastWin32Error();
            var usages = new List<string>();
            for (int i = 0; i < count; ++i)
                usages.Add(Marshal.PtrToStringAnsi(Marshal.ReadIntPtr(buffer, i * IntPtr.Size)));
            return string.Join(", ", usages);
        }
        finally { Marshal.FreeHGlobal(buffer); }
    }

    public static void Check(string host, int port)
    {
        // Capture the same logical ROOT store that Plenty enumerates, before
        // Schannel has an opportunity to retrieve missing trust anchors.
        var installed = new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase);
        using (var roots = new X509Store(StoreName.Root, StoreLocation.CurrentUser))
        {
            roots.Open(OpenFlags.ReadOnly | OpenFlags.OpenExistingOnly);
            foreach (var cert in roots.Certificates)
            {
                using (cert) { installed[cert.Thumbprint] = ValidUses(cert); }
            }
        }

        using (var tcp = new TcpClient(host, port))
        using (var tls = new SslStream(tcp.GetStream(), false,
            (sender, leaf, chain, errors) =>
            {
                Console.WriteLine("{0} TLS policy: {1}", host, errors);
                if (chain != null)
                {
                    foreach (var element in chain.ChainElements)
                    {
                        var cert = element.Certificate;
                        string uses;
                        Console.WriteLine("{0} | {1} | ROOT before probe: {2}",
                            cert.Subject, cert.Thumbprint, installed.TryGetValue(cert.Thumbprint, out uses) ? uses : "absent");
                        foreach (var status in element.ChainElementStatus)
                            Console.WriteLine("  {0}", status.Status);
                    }
                }
                return errors == SslPolicyErrors.None;
            }))
        {
            tls.AuthenticateAsClient(host);
        }
    }
}
