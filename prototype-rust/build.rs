//! Deux aides pour l'edition de liens : la bibliotheque OpenGL de Windows, et les deux symboles que les pilotes NVIDIA et AMD lisent dans la table
//! d'exportation du programme lui-meme.

use std::path::PathBuf;

fn main() {
    println!("cargo:rerun-if-changed=build.rs");
    let msvc = std::env::var("CARGO_CFG_TARGET_ENV").as_deref() == Ok("msvc");
    let sortie = PathBuf::from(std::env::var("OUT_DIR").expect("OUT_DIR"));
    if !msvc {
        // Rust ne livre pas de bibliotheque d'import pour OpenGL ; lld se lie directement a la DLL. Copiee seule : le dossier systeme entier en cacherait d'autres.
        let windows = std::env::var("SystemRoot").unwrap_or("C:\\Windows".into());
        std::fs::copy(PathBuf::from(windows).join("System32").join("opengl32.dll"), sortie.join("opengl32.dll")).expect("opengl32.dll");
        println!("cargo:rustc-link-search=native={}", sortie.display());
    }
    if std::env::var_os("CARGO_FEATURE_CARTE_DEDIEE").is_none() {
        return;
    }
    let symboles = ["NvOptimusEnablement", "AmdPowerXpressRequestHighPerformance"];
    if msvc {
        symboles.iter().for_each(|s| println!("cargo:rustc-link-arg-bins=/EXPORT:{s},DATA"));
    } else {
        // Sans les outils de Microsoft, la liste des exportations passe par un fichier .def.
        let def = sortie.join("carte.def");
        let lignes: String = symboles.iter().map(|s| format!("    {s} DATA\n")).collect();
        std::fs::write(&def, format!("EXPORTS\n{lignes}")).expect("ecriture de carte.def");
        println!("cargo:rustc-link-arg-bins={}", def.display());
    }
}
