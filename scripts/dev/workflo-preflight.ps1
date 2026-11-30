[CmdletBinding()]
param(
    [switch]$RepairCurrentSessionPath,
    [switch]$CheckGitHubAccess,
    [switch]$RequireGitHubCli,
    [switch]$RequirePython,
    [switch]$CheckGoDependencies,
    [switch]$CheckDocker,
    [switch]$CheckPostgres,
    [string]$Remote = "origin",
    [string]$ControlPlaneOrigin = ""
)

$ErrorActionPreference = "Stop"
$script:Failures = New-Object System.Collections.Generic.List[string]
$script:Warnings = New-Object System.Collections.Generic.List[string]
$script:PassCount = 0

function Write-Pass {
    param([string]$Name, [string]$Detail)
    $script:PassCount++
    Write-Host ("[PASS] {0}: {1}" -f $Name, $Detail)
}

function Write-Warn {
    param([string]$Name, [string]$Detail)
    $script:Warnings.Add(("{0}: {1}" -f $Name, $Detail))
    Write-Host ("[WARN] {0}: {1}" -f $Name, $Detail)
}

function Write-Fail {
    param([string]$Name, [string]$Detail)
    $script:Failures.Add(("{0}: {1}" -f $Name, $Detail))
    Write-Host ("[FAIL] {0}: {1}" -f $Name, $Detail)
}

function Add-ProcessPath {
    param(
        [string]$Directory,
        [switch]$AtEnd
    )
    if (-not $Directory -or -not (Test-Path -LiteralPath $Directory -PathType Container)) {
        return $false
    }

    $resolved = [System.IO.Path]::GetFullPath($Directory).TrimEnd('\')
    $remaining = @($env:Path -split ';' | Where-Object {
        if (-not $_) { return $false }
        try {
            return ([System.IO.Path]::GetFullPath($_).TrimEnd('\') -ine $resolved)
        } catch {
            return $true
        }
    })
    # Reorder the selected directory even when already present, otherwise an
    # older executable can continue to win resolution. GOBIN may be appended
    # so it does not shadow the selected Go toolchain.
    if ($AtEnd) {
        $env:Path = (@($remaining) + @($resolved)) -join ';'
    } else {
        $env:Path = (@($resolved) + $remaining) -join ';'
    }
    return $true
}

function Get-ApplicationPath {
    param([string]$Name)
    $command = Get-Command $Name -CommandType Application -ErrorAction SilentlyContinue |
        Select-Object -First 1
    if ($null -eq $command) {
        return $null
    }
    if ($command.Source) {
        return $command.Source
    }
    return $command.Path
}

Write-Host "Workflo developer preflight"
Write-Host ("PowerShell: {0}" -f $PSVersionTable.PSVersion)
Write-Host ("PATH repair: {0}" -f [bool]$RepairCurrentSessionPath)
Write-Host "This script never installs tools, prints credentials, or writes permanent PATH settings."
Write-Host ""

# 1. Repository and Git access.
$gitExe = Get-ApplicationPath "git"
if (-not $gitExe) {
    Write-Fail "Git" "git.exe is not on PATH. Install Git for Windows or add its cmd directory to PATH."
    $repoRoot = $null
} else {
    $gitVersion = (& $gitExe --version 2>$null | Out-String).Trim()
    if ($gitVersion -match '^git version ') {
        Write-Pass "Git" $gitVersion
    } else {
        Write-Fail "Git" "git.exe was found but did not return a usable version."
    }

    $repoRoot = (& $gitExe rev-parse --show-toplevel 2>$null | Out-String).Trim()
    if ($repoRoot) {
        Write-Pass "Repository root" $repoRoot
    } else {
        $repoRoot = $null
        Write-Fail "Repository" "Run this script from inside the Workflo Git checkout."
    }
}

if ($repoRoot) {
    $modulePath = Join-Path $repoRoot "apps/workflo-cli-go/go.mod"
    if (Test-Path -LiteralPath $modulePath -PathType Leaf) {
        $moduleText = Get-Content -LiteralPath $modulePath -Raw
        $goDirective = [regex]::Match($moduleText, '(?m)^\s*go\s+([0-9]+\.[0-9]+\.[0-9]+)\s*$')
        if ($goDirective.Success) {
            $script:RequiredGoVersion = $goDirective.Groups[1].Value
            Write-Pass "Go module" ("go.mod requires Go {0}" -f $script:RequiredGoVersion)
        } else {
            $script:RequiredGoVersion = "1.25.5"
            Write-Fail "Go module" "Could not read a pinned three-part Go version from apps/workflo-cli-go/go.mod."
        }
    } else {
        $script:RequiredGoVersion = "1.25.5"
        Write-Fail "Go module" "apps/workflo-cli-go/go.mod is missing from this checkout."
    }

    $branch = (& $gitExe -C $repoRoot branch --show-current 2>$null | Out-String).Trim()
    $head = (& $gitExe -C $repoRoot rev-parse --short=12 HEAD 2>$null | Out-String).Trim()
    $dirty = (& $gitExe -C $repoRoot status --porcelain 2>$null | Out-String)
    if (-not $branch) {
        $branch = "DETACHED"
    }
    if ($head) {
        $dirtyCount = @($dirty -split "`r?`n" | Where-Object { $_ }).Count
        Write-Pass "Checkout identity" ("branch={0}; commit={1}; changed paths={2}" -f $branch, $head, $dirtyCount)
        if ($dirtyCount -gt 0) {
            Write-Warn "Working tree" "There are local changes. Preserve them; this preflight does not clean, reset, stash or overwrite files."
        }
    } else {
        Write-Fail "Checkout identity" "Could not resolve the current commit."
    }

    $remoteUrl = (& $gitExe -C $repoRoot remote get-url $Remote 2>$null)
    if ($LASTEXITCODE -eq 0 -and $remoteUrl) {
        Write-Pass "Git remote" ("Remote '{0}' is configured." -f $Remote)
        if ($CheckGitHubAccess) {
            & $gitExe -C $repoRoot ls-remote --exit-code $Remote HEAD *> $null
            if ($LASTEXITCODE -eq 0) {
                Write-Pass "GitHub read access" "git ls-remote completed for the configured remote."
            } else {
                Write-Fail "GitHub read access" "Could not read the configured remote. Check network, DNS and Git credentials; the remote URL was not printed."
            }
        } else {
            Write-Warn "GitHub read access" "Not tested. Re-run with -CheckGitHubAccess."
        }
    } else {
        Write-Fail "Git remote" ("Remote '{0}' is missing. Configure the intended repository remote." -f $Remote)
    }
}

# 2. Go and gofmt. Prefer a toolchain meeting the go.mod minimum, even if
# another Go installation currently appears first on PATH.
$pathGoCommands = @(Get-Command "go" -All -CommandType Application -ErrorAction SilentlyContinue)
$pathGoExecutables = @($pathGoCommands | ForEach-Object {
    if ($_.Source) { $_.Source } else { $_.Path }
} | Where-Object { $_ } | Select-Object -Unique)
if ($pathGoExecutables.Count -gt 0) {
    Write-Pass "Go PATH entries" ($pathGoExecutables -join "; ")
} else {
    Write-Warn "Go PATH entries" "go.exe is not currently discoverable through PATH."
}

$goBinCandidates = @()
if ($env:GOROOT) {
    $goBinCandidates += (Join-Path $env:GOROOT "bin")
}
$goBinCandidates += @(
    "C:\Program Files\Go\bin",
    "C:\Go\bin",
    (Join-Path $env:LOCALAPPDATA "Programs\Go\bin"),
    # Common custom Workflo installation path used by developer workstations.
    (Join-Path $env:LOCALAPPDATA "Programs\workflo-go\go\bin"),
    (Join-Path $env:USERPROFILE "scoop\apps\go\current\bin")
)
if ($env:WORKFLO_GO_ROOT) {
    $configuredRoot = $env:WORKFLO_GO_ROOT
    $configuredBin = if ((Split-Path -Leaf $configuredRoot) -ieq "bin") {
        $configuredRoot
    } else {
        Join-Path $configuredRoot "bin"
    }
    $goBinCandidates = @($configuredBin) + $goBinCandidates
}

$goExeCandidates = @($pathGoExecutables)
foreach ($candidateBin in $goBinCandidates) {
    $goExeCandidates += (Join-Path $candidateBin "go.exe")
}
$goExeCandidates = @($goExeCandidates | Select-Object -Unique | Where-Object {
    Test-Path -LiteralPath $_ -PathType Leaf
})

$goExe = $null
$firstGoExe = $null
$goVersionFindings = New-Object System.Collections.Generic.List[string]
foreach ($candidateGoExe in $goExeCandidates) {
    if (-not $firstGoExe) { $firstGoExe = $candidateGoExe }
    $candidateVersionOutput = (& $candidateGoExe version 2>&1 | Out-String).Trim()
    if ($candidateVersionOutput -match 'go([0-9]+\.[0-9]+\.[0-9]+)') {
        $candidateVersion = $Matches[1]
        $goVersionFindings.Add(("{0} => {1}" -f $candidateGoExe, $candidateVersion))
        # go.mod's "go" directive is a minimum toolchain requirement.
        # A newer installed Go is valid; prefer the first PATH candidate that
        # meets the minimum, then inspect the remaining known install roots.
        if ([version]$candidateVersion -ge [version]$script:RequiredGoVersion) {
            $goExe = $candidateGoExe
            break
        }
    }
}

if ($goExe) {
    $selectedGoDirectory = Split-Path -Parent $goExe
    if ($RepairCurrentSessionPath) {
        if (Add-ProcessPath $selectedGoDirectory) {
            Write-Pass "PATH repair" ("Prioritized a Go installation meeting minimum {0} for this PowerShell process: {1}" -f $script:RequiredGoVersion, $selectedGoDirectory)
        }
    } elseif ($pathGoExecutables.Count -eq 0 -or $pathGoExecutables[0] -ine $goExe) {
        Write-Warn "Go PATH" ("Pinned Go {0} exists at {1}, but PATH has not been repaired. Re-run with -RepairCurrentSessionPath." -f $script:RequiredGoVersion, $goExe)
    }
} else {
    $goExe = $firstGoExe
}

if (-not $goExe) {
    Write-Fail "Go" "go.exe is not on PATH and was not found in standard install locations. Do not install a second copy until the existing installation has been located."
} else {
    $goVersionOutput = (& $goExe version 2>&1 | Out-String).Trim()
    if ($LASTEXITCODE -eq 0 -and $goVersionOutput -match 'go([0-9]+\.[0-9]+\.[0-9]+)') {
        $actualGoVersion = $Matches[1]
        if ([version]$actualGoVersion -ge [version]$script:RequiredGoVersion) {
            Write-Pass "Go version" ("{0}; module minimum is {1}" -f $goVersionOutput, $script:RequiredGoVersion)
        } else {
            Write-Fail "Go version" ("Found Go {0}; this module requires at least Go {1}. Existing candidates checked: {2}. Select an existing compatible installation or use the repository's pinned CI toolchain." -f $actualGoVersion, $script:RequiredGoVersion, ($goVersionFindings -join "; "))
        }

        $goRoot = (& $goExe env GOROOT 2>$null | Out-String).Trim()
        $goPath = (& $goExe env GOPATH 2>$null | Out-String).Trim()
        $goBin = (& $goExe env GOBIN 2>$null | Out-String).Trim()
        if ($LASTEXITCODE -eq 0 -and $goRoot) {
            $goBinDir = Join-Path $goRoot "bin"
            if ($RepairCurrentSessionPath) {
                Add-ProcessPath $goBinDir | Out-Null
            }
            $expectedGofmt = Join-Path $goBinDir "gofmt.exe"
            $gofmtCommands = @(Get-Command "gofmt" -All -CommandType Application -ErrorAction SilentlyContinue)
            $gofmtPaths = @($gofmtCommands | ForEach-Object {
                if ($_.Source) { $_.Source } else { $_.Path }
            } | Where-Object { $_ } | Select-Object -Unique)
            if ($gofmtPaths.Count -gt 0) {
                Write-Pass "gofmt PATH entries" ($gofmtPaths -join "; ")
            }
            $gofmtExe = Get-ApplicationPath "gofmt"
            if (-not $gofmtExe -and (Test-Path -LiteralPath $expectedGofmt -PathType Leaf)) {
                $gofmtExe = $expectedGofmt
            }
            if ($gofmtExe) {
                $resolvedGofmt = [System.IO.Path]::GetFullPath($gofmtExe)
                $expectedGofmtPath = [System.IO.Path]::GetFullPath($expectedGofmt)
                if ($resolvedGofmt -ieq $expectedGofmtPath) {
                    Write-Pass "gofmt" ("Matches selected Go installation at {0}" -f $gofmtExe)
                } else {
                    Write-Fail "gofmt" ("PATH resolves to {0}, but selected go.exe expects {1}. Reorder PATH and rerun with -RepairCurrentSessionPath." -f $gofmtExe, $expectedGofmt)
                }
            } else {
                Write-Fail "gofmt" "gofmt.exe was not found in PATH or the selected GOROOT\bin directory."
            }

            if (-not $goBin) {
                $goBin = Join-Path $goPath "bin"
            }
            if ($goBin) {
                if ($RepairCurrentSessionPath) {
                    Add-ProcessPath $goBin -AtEnd | Out-Null
                }
                Write-Pass "Go install directory" $goBin
            }
            Write-Pass "Go environment" ("GOROOT={0}; GOOS={1}; GOARCH={2}" -f $goRoot, (& $goExe env GOOS), (& $goExe env GOARCH))
            $proxy = (& $goExe env GOPROXY 2>$null | Out-String).Trim()
            if ($proxy) {
                Write-Pass "Go module proxy" "Configured. Proxy URL is intentionally not printed."
            } else {
                Write-Warn "Go module proxy" "No GOPROXY value returned."
            }
        } else {
            Write-Fail "Go environment" "go env could not resolve GOROOT."
        }
    } else {
        Write-Fail "Go version" "The located go.exe did not return a valid version."
    }
}
# 3. Python is needed for the FastAPI control-plane and migration test suite, not for the Go CLI binary.
if ($RequirePython) {
    $pythonExe = Get-ApplicationPath "python"
    $pythonArgs = @()
    if (-not $pythonExe) {
        $pyExe = Get-ApplicationPath "py"
        if ($pyExe) {
            $pythonExe = $pyExe
            $pythonArgs = @("-3.11")
        }
    }
    if (-not $pythonExe) {
        Write-Fail "Python" "Python 3.11+ was requested but neither python.exe nor the py launcher is on PATH."
    } else {
        $pythonVersionOutput = (& $pythonExe @pythonArgs --version 2>&1 | Out-String).Trim()
        if ($LASTEXITCODE -eq 0 -and $pythonVersionOutput -match 'Python\s+([0-9]+\.[0-9]+\.[0-9]+)') {
            $pythonVersion = [version]$Matches[1]
            if ($pythonVersion -ge [version]"3.11.0") {
                Write-Pass "Python" $pythonVersionOutput
                & $pythonExe @pythonArgs -m pip --version *> $null
                if ($LASTEXITCODE -eq 0) {
                    Write-Pass "pip" "pip is available through the selected Python interpreter."
                } else {
                    Write-Fail "pip" "The selected Python interpreter cannot run python -m pip."
                }
            } else {
                Write-Fail "Python" ("Found {0}; control-plane CI targets Python 3.11 or newer." -f $pythonVersionOutput)
            }
        } else {
            Write-Fail "Python" "The selected Python command did not return a usable version."
        }
    }
} else {
    Write-Warn "Python" "Not required for the Go-only check. Add -RequirePython before control-plane or migration work."
}

# 4. Optional Go dependency and service checks.
if ($CheckGoDependencies) {
    if (-not $goExe -or -not $repoRoot) {
        Write-Fail "Go dependencies" "A valid Go installation and repository root are required."
    } else {
        $moduleRoot = Join-Path $repoRoot "apps/workflo-cli-go"
        Push-Location $moduleRoot
        try {
            & $goExe mod download *> $null
            if ($LASTEXITCODE -eq 0) {
                Write-Pass "Go module access" "Dependencies downloaded through the configured module proxy."
                & $goExe mod verify *> $null
                if ($LASTEXITCODE -eq 0) {
                    Write-Pass "Go module integrity" "All downloaded module content passed go mod verify."
                } else {
                    Write-Fail "Go module integrity" "go mod verify reported a checksum or cache problem."
                }
            } else {
                Write-Fail "Go module access" "Could not download module dependencies. Check proxy/DNS/network access."
            }
        } finally {
            Pop-Location
        }
    }
} else {
    Write-Warn "Go module access" "Not tested. Add -CheckGoDependencies to verify proxy access and module checksums."
}

if ($CheckDocker) {
    $dockerExe = Get-ApplicationPath "docker"
    if (-not $dockerExe) {
        Write-Fail "Docker" "docker.exe is not on PATH."
    } else {
        $dockerVersion = (& $dockerExe version --format '{{.Server.Version}}' 2>$null | Out-String).Trim()
        if ($LASTEXITCODE -eq 0 -and $dockerVersion) {
            Write-Pass "Docker Engine" ("Server version {0}" -f $dockerVersion)
            & $dockerExe compose version *> $null
            if ($LASTEXITCODE -eq 0) {
                Write-Pass "Docker Compose" "docker compose is available."
            } else {
                Write-Fail "Docker Compose" "Docker CLI is available but the Compose plugin is missing."
            }
        } else {
            Write-Fail "Docker Engine" "Docker CLI is installed, but the engine is unreachable. Start Docker Desktop or the configured daemon."
        }
    }
} else {
    Write-Warn "Docker" "Not tested. Add -CheckDocker when using Docker to provision local test services."
}

if ($CheckPostgres) {
    if (-not $env:WORKFLO_TEST_POSTGRES_URL) {
        Write-Fail "PostgreSQL" "WORKFLO_TEST_POSTGRES_URL is not set. Supply an isolated test database URL; do not use production."
    } else {
        $postgresPython = Get-ApplicationPath "python"
        $postgresPythonArgs = @()
        if (-not $postgresPython) {
            $postgresPython = Get-ApplicationPath "py"
            if ($postgresPython) { $postgresPythonArgs = @("-3.11") }
        }
        if (-not $postgresPython) {
            Write-Fail "PostgreSQL" "Python is required for the SQLAlchemy connection probe."
        } else {
            $postgresProbe = @'
import asyncio
import os
from sqlalchemy.ext.asyncio import create_async_engine

async def main():
    url = os.environ.get("WORKFLO_TEST_POSTGRES_URL", "")
    if not url:
        raise RuntimeError("WORKFLO_TEST_POSTGRES_URL is unset")
    engine = create_async_engine(
        url,
        pool_pre_ping=True,
        connect_args={"timeout": 5},
    )
    try:
        async with engine.connect() as connection:
            row = (await connection.exec_driver_sql("""
                SELECT r.rolsuper, r.rolbypassrls,
                       EXISTS (
                           SELECT 1
                           FROM pg_class c
                           JOIN pg_namespace n ON n.oid = c.relnamespace
                           WHERE n.nspname = current_schema()
                             AND c.relname IN (
                                 'projects', 'organization_memberships',
                                 'test_runs', 'run_attempts'
                             )
                             AND pg_get_userbyid(c.relowner) = current_user
                       )
                FROM pg_roles r
                WHERE r.rolname = current_user
            """)).one()
            if row[0] or row[1] or row[2]:
                raise RuntimeError("Database role is superuser, BYPASSRLS or owns a protected table")
    finally:
        await engine.dispose()

asyncio.run(main())
'@
            & $postgresPython @postgresPythonArgs -c $postgresProbe *> $null
            if ($LASTEXITCODE -eq 0) {
                Write-Pass "PostgreSQL" "Connected through SQLAlchemy using a non-superuser, non-BYPASSRLS, non-owner role."
            } else {
                Write-Fail "PostgreSQL" "Connection failed, SQLAlchemy/asyncpg is unavailable, or the database role is privileged. The DSN and server response were not printed."
            }
        }
    }
} else {
    Write-Warn "PostgreSQL" "Not tested. Add -CheckPostgres with WORKFLO_TEST_POSTGRES_URL set to an isolated test database."
}

# 5. GitHub CLI is optional for read-only Git operations; require it only when the workflow needs gh.
$ghExe = Get-ApplicationPath "gh"
if ($RequireGitHubCli -and -not $ghExe) {
    Write-Fail "GitHub CLI" "gh.exe is required but not on PATH."
} elseif ($ghExe) {
    if ($RequireGitHubCli) {
        & $ghExe auth status --hostname github.com *> $null
        if ($LASTEXITCODE -eq 0) {
            Write-Pass "GitHub CLI auth" "gh reports an authenticated github.com session."
        } else {
            Write-Fail "GitHub CLI auth" "gh is installed but not authenticated. Run gh auth login."
        }
    } else {
        Write-Pass "GitHub CLI" "Installed; authentication was not requested or inspected."
    }
} else {
    Write-Warn "GitHub CLI" "Not installed. Git remote access is tested independently and does not require gh."
}

# 5. Optional control-plane reachability check. This is an unauthenticated health probe only.
if ($ControlPlaneOrigin) {
    try {
        $uri = [System.Uri]::new($ControlPlaneOrigin)
        if ($uri.UserInfo -or $uri.Query -or $uri.Fragment -or $uri.AbsolutePath -ne "/") {
            throw "Provide only an origin: scheme, host and optional port."
        }
        if ($uri.Scheme -ne "https") {
            $ip = [System.Net.IPAddress]::None
            $isNumericLoopback = [System.Net.IPAddress]::TryParse($uri.Host, [ref]$ip) -and [System.Net.IPAddress]::IsLoopback($ip)
            if (-not ($uri.Scheme -eq "http" -and $isNumericLoopback)) {
                throw "HTTPS is required except for numeric loopback HTTP."
            }
        }
        $healthUri = $uri.GetLeftPart([System.UriPartial]::Authority) + "/v1/health"
        $response = Invoke-WebRequest -UseBasicParsing -Uri $healthUri -Method Get -TimeoutSec 8 -MaximumRedirection 0
        if ($response.StatusCode -eq 200) {
            Write-Pass "Control plane" "Unauthenticated /v1/health returned HTTP 200. This does not verify login, run admission or execution."
        } else {
            Write-Fail "Control plane" ("Health endpoint returned HTTP {0}." -f $response.StatusCode)
        }
    } catch {
        Write-Fail "Control plane" "Health probe failed or origin was invalid. The response body and URL are not printed."
    }
} else {
    Write-Warn "Control plane" "Not tested. Supply -ControlPlaneOrigin https://<origin> when a staging endpoint is available."
}

Write-Host ""
Write-Host ("Passed: {0}; Warnings: {1}; Failed: {2}" -f $script:PassCount, $script:Warnings.Count, $script:Failures.Count)
if ($script:Warnings.Count -gt 0) {
    Write-Host "Warnings:"
    foreach ($warning in $script:Warnings) { Write-Host ("  - {0}" -f $warning) }
}
if ($script:Failures.Count -gt 0) {
    Write-Host "Failures:"
    foreach ($failure in $script:Failures) { Write-Host ("  - {0}" -f $failure) }
    throw "Workflo preflight failed. Fix the reported blockers and rerun this script."
}

Write-Host "Preflight passed for the requested checks. Unrequested systems remain UNVERIFIED."
