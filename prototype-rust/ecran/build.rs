use std::path::{Path, PathBuf};

fn main() {
    let cible = std::env::var("TARGET").expect("TARGET");
    if cible.ends_with("-msvc") {
        return tauri_build::build();
    }
    // Icone et version incrustees dans le .exe : tauri-build appelle alors windres, que Rust ne livre pas. Il saute cette etape s'il croit compiler pour un autre
    // systeme ; la vraie cible est rendue ensuite au reste de la construction (l'icone de la fenetre, elle, est bien la).
    unsafe { std::env::set_var("TARGET", "x86_64-unknown-linux-gnu") };
    tauri_build::build();
    println!("cargo:rustc-env=TAURI_ENV_TARGET_TRIPLE={cible}");
    copier_webview2();
}

/// Hors MSVC, le programme a besoin de WebView2Loader.dll a cote de lui : elle est livree avec le paquet webview2-com-sys, qui la range dans son dossier de construction.
fn copier_webview2() {
    let sortie = PathBuf::from(std::env::var("OUT_DIR").expect("OUT_DIR")); // <profil>/build/casual-ecran/<empreinte>/out, ou <profil>/build/casual-ecran-<empreinte>/out
    let construction = sortie.ancestors().find(|d| d.ends_with("build")).expect("dossier build");
    let dossiers = |d: &Path| -> Vec<PathBuf> { std::fs::read_dir(d).into_iter().flatten().flatten().map(|e| e.path()).collect() };
    let dll = dossiers(construction)
        .into_iter()
        .filter(|d| d.file_name().is_some_and(|n| n.to_string_lossy().starts_with("webview2-com-sys")))
        .flat_map(|d| [vec![d.clone()], dossiers(&d)].concat())
        .map(|d| d.join("out").join("x64").join("WebView2Loader.dll"))
        .find(|f| f.exists())
        .expect("WebView2Loader.dll introuvable");
    std::fs::copy(dll, construction.with_file_name("WebView2Loader.dll")).expect("copie de WebView2Loader.dll");
}
