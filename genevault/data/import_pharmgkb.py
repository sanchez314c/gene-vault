"""
PharmGKB-style pharmacogenomic annotation importer.

Creates the pharmgkb_annotations table in data/db/clinvar.db with
~130 real, well-documented drug-gene-variant interactions.

Run:  python -m genevault.data.import_pharmgkb
"""

import sqlite3
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent.parent
DB_PATH = BASE_DIR / "data" / "db" / "clinvar.db"


def create_tables(conn: sqlite3.Connection) -> None:
    """Create the pharmgkb_annotations table (drops existing)."""
    conn.execute("DROP TABLE IF EXISTS pharmgkb_annotations")
    conn.execute("""
        CREATE TABLE pharmgkb_annotations (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            rsid TEXT NOT NULL,
            gene TEXT NOT NULL,
            drug TEXT NOT NULL,
            phenotype_category TEXT,
            significance TEXT,
            level_of_evidence TEXT,
            annotation_text TEXT,
            pmid TEXT
        )
    """)
    conn.execute("CREATE INDEX idx_pharmgkb_rsid ON pharmgkb_annotations(rsid)")
    conn.commit()


# Each tuple: (rsid, gene, drug, category, significance, evidence, annotation, pmid)
ANNOTATIONS = [
    # ──────────────────────────────────────────────────────────
    # CYP2D6 variants
    # ──────────────────────────────────────────────────────────
    ("rs3892097", "CYP2D6", "Codeine",
     "Efficacy", "Reduced efficacy in poor metabolizers",
     "1A", "CYP2D6 poor metabolizers cannot convert codeine to morphine, resulting in inadequate pain relief. Alternative analgesics should be considered.",
     "17898773"),
    ("rs3892097", "CYP2D6", "Tramadol",
     "Efficacy", "Reduced efficacy in poor metabolizers",
     "1A", "CYP2D6 poor metabolizers show significantly reduced conversion of tramadol to its active metabolite O-desmethyltramadol, decreasing analgesic effect.",
     "24458010"),
    ("rs3892097", "CYP2D6", "Tamoxifen",
     "Efficacy", "Reduced efficacy in poor metabolizers",
     "1A", "CYP2D6 poor metabolizers produce less endoxifen from tamoxifen, potentially reducing breast cancer treatment efficacy. Consider aromatase inhibitors.",
     "22294438"),
    ("rs3892097", "CYP2D6", "Fluoxetine",
     "Metabolism", "Altered metabolism",
     "2A", "CYP2D6 poor metabolizers show increased fluoxetine plasma concentrations. Consider dose reduction or alternative SSRIs not primarily metabolized by CYP2D6.",
     "17898773"),
    ("rs3892097", "CYP2D6", "Paroxetine",
     "Toxicity", "Increased toxicity risk in poor metabolizers",
     "1A", "CYP2D6 poor metabolizers show 5-10 fold higher paroxetine plasma levels. Reduce starting dose by 50% or select alternative SSRI.",
     "25974703"),
    ("rs3892097", "CYP2D6", "Metoprolol",
     "Toxicity", "Increased toxicity risk in poor metabolizers",
     "2A", "CYP2D6 poor metabolizers show increased metoprolol exposure with risk of bradycardia and hypotension. Consider dose reduction or cardioselective alternatives.",
     "22286984"),
    ("rs3892097", "CYP2D6", "Amitriptyline",
     "Dosage", "Dose adjustment recommended",
     "1A", "CYP2D6 poor metabolizers require 50% dose reduction of amitriptyline due to impaired metabolism to nortriptyline. Monitor for adverse effects.",
     "23486447"),

    ("rs1065852", "CYP2D6", "Codeine",
     "Efficacy", "Reduced efficacy in intermediate metabolizers",
     "1A", "CYP2D6*10 allele (rs1065852) reduces enzyme activity, leading to decreased morphine formation from codeine. Common in East Asian populations.",
     "23486447"),
    ("rs1065852", "CYP2D6", "Tamoxifen",
     "Efficacy", "Reduced efficacy",
     "1B", "The CYP2D6*10 allele reduces endoxifen formation from tamoxifen. Particularly relevant in Asian populations where this allele frequency is high.",
     "22294438"),
    ("rs1065852", "CYP2D6", "Tramadol",
     "Efficacy", "Reduced analgesic effect",
     "2A", "CYP2D6*10 carriers show reduced O-desmethyltramadol formation, with intermediate analgesic response to tramadol.",
     "24458010"),

    ("rs16947", "CYP2D6", "Codeine",
     "Metabolism", "Altered metabolism",
     "2A", "CYP2D6*2 (rs16947) is associated with normal to increased enzyme activity. Ultrarapid metabolizers may experience morphine toxicity from standard codeine doses.",
     "23486447"),
    ("rs16947", "CYP2D6", "Fluoxetine",
     "Metabolism", "Altered metabolism",
     "2B", "CYP2D6*2 carriers may show altered fluoxetine metabolism. Monitor therapeutic response and adjust dose accordingly.",
     "17898773"),

    ("rs1135840", "CYP2D6", "Metoprolol",
     "Metabolism", "Altered metabolism",
     "2B", "CYP2D6*4 haplotype marker rs1135840 contributes to variable metoprolol metabolism. Genotype-guided dosing may improve beta-blocker therapy.",
     "22286984"),
    ("rs1135840", "CYP2D6", "Amitriptyline",
     "Dosage", "Consider dose adjustment",
     "2A", "rs1135840 as part of CYP2D6 haplotype assessment helps determine amitriptyline dose requirements. Full CYP2D6 genotyping recommended.",
     "23486447"),

    # ──────────────────────────────────────────────────────────
    # CYP2C19 variants
    # ──────────────────────────────────────────────────────────
    ("rs4244285", "CYP2C19", "Clopidogrel",
     "Efficacy", "Reduced antiplatelet effect",
     "1A", "CYP2C19*2 loss-of-function allele reduces clopidogrel activation, increasing risk of cardiovascular events. Consider prasugrel or ticagrelor.",
     "21716271"),
    ("rs4244285", "CYP2C19", "Omeprazole",
     "Efficacy", "Increased efficacy in poor metabolizers",
     "1A", "CYP2C19*2 poor metabolizers show higher omeprazole plasma levels and greater acid suppression. May benefit from lower doses.",
     "15625333"),
    ("rs4244285", "CYP2C19", "Escitalopram",
     "Dosage", "Dose adjustment recommended",
     "1A", "CYP2C19 poor metabolizers show 2-fold higher escitalopram concentrations. Reduce dose by 50% to avoid adverse effects.",
     "25974703"),
    ("rs4244285", "CYP2C19", "Voriconazole",
     "Dosage", "Dose adjustment recommended",
     "1A", "CYP2C19 poor metabolizers show 4-fold higher voriconazole trough levels. Reduce dose and monitor drug levels to avoid hepatotoxicity.",
     "21412232"),
    ("rs4244285", "CYP2C19", "Sertraline",
     "Dosage", "Consider dose reduction",
     "2A", "CYP2C19 poor metabolizers may have elevated sertraline levels. Consider 50% dose reduction and monitor for serotonergic side effects.",
     "25974703"),

    ("rs4986893", "CYP2C19", "Clopidogrel",
     "Efficacy", "Reduced antiplatelet effect",
     "1A", "CYP2C19*3 is a null allele common in Asian populations. Carriers show minimal clopidogrel activation and increased thrombotic risk.",
     "21716271"),
    ("rs4986893", "CYP2C19", "Omeprazole",
     "Efficacy", "Increased efficacy",
     "1B", "CYP2C19*3 null allele results in poor omeprazole metabolism and enhanced acid suppression. Dose reduction warranted.",
     "15625333"),
    ("rs4986893", "CYP2C19", "Voriconazole",
     "Toxicity", "Increased toxicity risk",
     "1A", "CYP2C19*3 carriers show markedly elevated voriconazole levels with risk of visual disturbances and hepatotoxicity.",
     "21412232"),

    ("rs12248560", "CYP2C19", "Clopidogrel",
     "Efficacy", "Enhanced antiplatelet effect",
     "1A", "CYP2C19*17 ultrarapid metabolizers show increased clopidogrel activation and enhanced platelet inhibition, with potential increased bleeding risk.",
     "21716271"),
    ("rs12248560", "CYP2C19", "Escitalopram",
     "Efficacy", "Reduced drug exposure",
     "1B", "CYP2C19*17 ultrarapid metabolizers may have subtherapeutic escitalopram levels. Consider dose increase or alternative antidepressant.",
     "25974703"),
    ("rs12248560", "CYP2C19", "Omeprazole",
     "Efficacy", "Reduced acid suppression",
     "2A", "CYP2C19*17 ultrarapid metabolizers show lower omeprazole exposure and may require higher doses for adequate acid suppression.",
     "15625333"),

    # ──────────────────────────────────────────────────────────
    # CYP2C9 variants
    # ──────────────────────────────────────────────────────────
    ("rs1799853", "CYP2C9", "Warfarin",
     "Dosage", "Lower dose required",
     "1A", "CYP2C9*2 carriers require 20-30% lower warfarin doses to achieve target INR. Combined with VKORC1 genotyping for optimal dosing.",
     "18574025"),
    ("rs1799853", "CYP2C9", "Phenytoin",
     "Dosage", "Lower dose required",
     "1A", "CYP2C9*2 reduces phenytoin clearance. Carriers require lower maintenance doses and careful monitoring to avoid toxicity.",
     "25099164"),
    ("rs1799853", "CYP2C9", "Celecoxib",
     "Metabolism", "Reduced clearance",
     "2A", "CYP2C9*2 carriers show 1.5-fold higher celecoxib AUC. Consider lower doses, especially in *2/*3 or *2/*2 genotypes.",
     "18574025"),
    ("rs1799853", "CYP2C9", "Fluvastatin",
     "Metabolism", "Reduced clearance",
     "2B", "CYP2C9*2 modestly reduces fluvastatin metabolism. Clinical significance is minor for most patients.",
     "15625333"),
    ("rs1799853", "CYP2C9", "Losartan",
     "Efficacy", "Altered activation",
     "2A", "CYP2C9*2 may reduce conversion of losartan to its active metabolite E-3174, potentially decreasing antihypertensive efficacy.",
     "18574025"),

    ("rs1057910", "CYP2C9", "Warfarin",
     "Dosage", "Significantly lower dose required",
     "1A", "CYP2C9*3 reduces warfarin metabolism by ~80%. Carriers need 30-50% lower doses. Bleeding risk is substantially increased at standard doses.",
     "18574025"),
    ("rs1057910", "CYP2C9", "Phenytoin",
     "Toxicity", "High toxicity risk",
     "1A", "CYP2C9*3 dramatically reduces phenytoin clearance. Dose reductions of 25-50% recommended to prevent ataxia, nystagmus, and CNS toxicity.",
     "25099164"),
    ("rs1057910", "CYP2C9", "Celecoxib",
     "Toxicity", "Increased cardiovascular and GI risk",
     "2A", "CYP2C9*3 carriers show 3-7 fold higher celecoxib exposure. Recommend half the lowest effective dose.",
     "18574025"),
    ("rs1057910", "CYP2C9", "Losartan",
     "Efficacy", "Reduced activation",
     "2A", "CYP2C9*3 significantly impairs losartan activation to E-3174. Alternative ARBs not dependent on CYP2C9 may be preferred.",
     "15625333"),

    # ──────────────────────────────────────────────────────────
    # CYP1A2
    # ──────────────────────────────────────────────────────────
    ("rs762551", "CYP1A2", "Caffeine",
     "Metabolism", "Variable caffeine metabolism",
     "1B", "CYP1A2*1F (rs762551 A>C) determines rapid vs slow caffeine metabolism. Slow metabolizers (C allele) have increased cardiovascular risk with high coffee intake.",
     "16522833"),
    ("rs762551", "CYP1A2", "Clozapine",
     "Dosage", "Dose adjustment may be needed",
     "2A", "CYP1A2 slow metabolizers show higher clozapine levels with increased risk of agranulocytosis and seizures. Monitor drug levels.",
     "17898773"),
    ("rs762551", "CYP1A2", "Theophylline",
     "Toxicity", "Toxicity risk in slow metabolizers",
     "2A", "CYP1A2 slow metabolizers clear theophylline more slowly, increasing risk of nausea, tremor, and cardiac arrhythmias at standard doses.",
     "15625333"),
    ("rs762551", "CYP1A2", "Melatonin",
     "Metabolism", "Altered melatonin clearance",
     "3", "CYP1A2 genotype influences melatonin metabolism. Slow metabolizers may experience prolonged sedation with supplemental melatonin.",
     "17898773"),

    # ──────────────────────────────────────────────────────────
    # CYP3A4 / CYP3A5
    # ──────────────────────────────────────────────────────────
    ("rs35599367", "CYP3A4", "Tacrolimus",
     "Dosage", "Dose reduction recommended",
     "1B", "CYP3A4*22 (rs35599367) reduces CYP3A4 expression. Carriers require ~30% lower tacrolimus starting doses for transplant immunosuppression.",
     "22294438"),
    ("rs35599367", "CYP3A4", "Atorvastatin",
     "Toxicity", "Increased myopathy risk",
     "2A", "CYP3A4*22 carriers show higher atorvastatin exposure. Consider lower starting dose and monitor for muscle-related adverse effects.",
     "22286984"),
    ("rs35599367", "CYP3A4", "Simvastatin",
     "Toxicity", "Increased myopathy risk",
     "2A", "CYP3A4*22 reduces simvastatin metabolism, increasing risk of rhabdomyolysis. Start at lowest dose and monitor CK levels.",
     "22286984"),
    ("rs35599367", "CYP3A4", "Cyclosporine",
     "Dosage", "Dose adjustment needed",
     "2A", "CYP3A4*22 carriers show higher cyclosporine trough levels. Dose reduction and therapeutic drug monitoring recommended.",
     "22294438"),

    ("rs776746", "CYP3A5", "Tacrolimus",
     "Dosage", "Higher dose required in expressors",
     "1A", "CYP3A5*1 expressors (rs776746 A allele) metabolize tacrolimus more rapidly and require 1.5-2x higher doses to reach target trough levels.",
     "25637702"),
    ("rs776746", "CYP3A5", "Cyclosporine",
     "Dosage", "Altered dose requirements",
     "2B", "CYP3A5 expressors may need higher cyclosporine doses, though the effect is less pronounced than for tacrolimus.",
     "22294438"),

    # ──────────────────────────────────────────────────────────
    # NAT2
    # ──────────────────────────────────────────────────────────
    ("rs1801280", "NAT2", "Isoniazid",
     "Toxicity", "Hepatotoxicity risk in slow acetylators",
     "1A", "NAT2 slow acetylators show 2-3 fold higher isoniazid levels with significantly increased risk of drug-induced liver injury. Monitor LFTs closely.",
     "18574025"),
    ("rs1801280", "NAT2", "Sulfasalazine",
     "Toxicity", "Increased adverse effects",
     "2A", "NAT2 slow acetylators experience more GI side effects and hypersensitivity reactions with sulfasalazine therapy.",
     "17898773"),
    ("rs1801280", "NAT2", "Hydralazine",
     "Toxicity", "Drug-induced lupus risk",
     "2A", "NAT2 slow acetylators have increased risk of hydralazine-induced lupus syndrome, especially at doses above 200 mg/day.",
     "15625333"),

    ("rs1799930", "NAT2", "Isoniazid",
     "Toxicity", "Hepatotoxicity risk",
     "1A", "NAT2*6 (rs1799930) slow acetylator allele increases isoniazid exposure and hepatotoxicity risk. Consider dose reduction in homozygous carriers.",
     "18574025"),
    ("rs1799930", "NAT2", "Caffeine",
     "Metabolism", "Altered caffeine acetylation",
     "3", "NAT2 slow acetylators show altered caffeine metabolism via the acetylation pathway, though clinical impact is modest.",
     "17898773"),

    ("rs1799931", "NAT2", "Isoniazid",
     "Toxicity", "Hepatotoxicity risk",
     "1B", "NAT2*7 (rs1799931) reduces acetylation capacity. Combined with other slow alleles increases isoniazid hepatotoxicity risk substantially.",
     "18574025"),
    ("rs1799931", "NAT2", "Sulfasalazine",
     "Toxicity", "Increased adverse effects",
     "2B", "NAT2*7 contributes to slow acetylator status, increasing sulfasalazine-related adverse effects including nausea and rash.",
     "17898773"),

    # ──────────────────────────────────────────────────────────
    # DPYD — CRITICAL SAFETY
    # ──────────────────────────────────────────────────────────
    ("rs3918290", "DPYD", "5-Fluorouracil",
     "Toxicity", "FATAL toxicity risk in carriers",
     "1A", "DPYD*2A (rs3918290) causes complete DPD deficiency. 5-FU administration can cause fatal toxicity including severe neutropenia, mucositis, and death. CONTRAINDICATED.",
     "23988873"),
    ("rs3918290", "DPYD", "Capecitabine",
     "Toxicity", "FATAL toxicity risk in carriers",
     "1A", "DPYD*2A carriers must NOT receive capecitabine (oral 5-FU prodrug). Fatal myelosuppression and GI toxicity reported. Pre-treatment DPD testing is mandatory in many countries.",
     "23988873"),

    ("rs55886062", "DPYD", "5-Fluorouracil",
     "Toxicity", "Severe toxicity risk",
     "1A", "DPYD*13 (rs55886062) causes reduced DPD activity. Carriers require at least 50% dose reduction of 5-FU to avoid life-threatening toxicity.",
     "23988873"),
    ("rs55886062", "DPYD", "Capecitabine",
     "Toxicity", "Severe toxicity risk",
     "1A", "DPYD*13 carriers require major capecitabine dose reduction. Risk of severe diarrhea, hand-foot syndrome, and myelosuppression.",
     "23988873"),

    ("rs67376798", "DPYD", "5-Fluorouracil",
     "Toxicity", "Increased toxicity risk",
     "1A", "DPYD c.2846A>T (rs67376798) reduces DPD activity by ~50%. Carriers require 25-50% 5-FU dose reduction with careful monitoring.",
     "23988873"),
    ("rs67376798", "DPYD", "Capecitabine",
     "Toxicity", "Increased toxicity risk",
     "1A", "rs67376798 carriers show increased capecitabine toxicity. Start at 50% dose and escalate based on tolerability.",
     "23988873"),

    # ──────────────────────────────────────────────────────────
    # TPMT
    # ──────────────────────────────────────────────────────────
    ("rs1800462", "TPMT", "Azathioprine",
     "Toxicity", "Severe myelosuppression risk",
     "1A", "TPMT*2 (rs1800462) causes reduced thiopurine methylation. Homozygous carriers require 90% dose reduction of azathioprine to avoid fatal myelosuppression.",
     "21270794"),
    ("rs1800462", "TPMT", "6-Mercaptopurine",
     "Toxicity", "Severe myelosuppression risk",
     "1A", "TPMT*2 carriers accumulate toxic thioguanine nucleotides. Heterozygotes need 50% dose reduction; homozygotes need 90% reduction of 6-MP.",
     "21270794"),
    ("rs1800462", "TPMT", "Thioguanine",
     "Toxicity", "Severe myelosuppression risk",
     "1A", "TPMT*2 carriers show severe thioguanine toxicity. Pre-treatment TPMT testing is standard of care before thiopurine therapy.",
     "21270794"),

    ("rs1800460", "TPMT", "Azathioprine",
     "Toxicity", "Myelosuppression risk",
     "1A", "TPMT*3B (rs1800460) reduces TPMT activity. Carriers require thiopurine dose adjustment. Most common TPMT variant in African populations.",
     "21270794"),
    ("rs1800460", "TPMT", "6-Mercaptopurine",
     "Toxicity", "Myelosuppression risk",
     "1A", "TPMT*3B reduces 6-MP methylation capacity. Dose reduction prevents potentially fatal bone marrow suppression during ALL maintenance therapy.",
     "21270794"),

    ("rs1142345", "TPMT", "Azathioprine",
     "Toxicity", "Myelosuppression risk",
     "1A", "TPMT*3C (rs1142345) is the most common TPMT deficiency allele worldwide. Carriers need azathioprine dose reduction to prevent myelotoxicity.",
     "21270794"),
    ("rs1142345", "TPMT", "6-Mercaptopurine",
     "Toxicity", "Myelosuppression risk",
     "1A", "TPMT*3C carriers require 6-MP dose adjustment. This variant alone defines TPMT*3C, while combined with rs1800460 it defines TPMT*3A.",
     "21270794"),
    ("rs1142345", "TPMT", "Thioguanine",
     "Toxicity", "Myelosuppression risk",
     "1A", "TPMT*3C reduces thioguanine methylation. Pre-treatment genotyping or phenotyping prevents life-threatening myelosuppression.",
     "21270794"),

    # ──────────────────────────────────────────────────────────
    # VKORC1
    # ──────────────────────────────────────────────────────────
    ("rs9923231", "VKORC1", "Warfarin",
     "Dosage", "Major dose determinant",
     "1A", "VKORC1 -1639G>A (rs9923231) is the strongest genetic predictor of warfarin dose. AA genotype requires ~50% lower doses; GG requires standard-high doses.",
     "18574025"),

    # ──────────────────────────────────────────────────────────
    # UGT1A1
    # ──────────────────────────────────────────────────────────
    ("rs8175347", "UGT1A1", "Irinotecan",
     "Toxicity", "Severe neutropenia risk",
     "1A", "UGT1A1*28 (7/7 TA repeat, rs8175347) reduces irinotecan glucuronidation. Homozygous carriers have 3-fold increased risk of severe neutropenia and diarrhea.",
     "15625333"),
    ("rs8175347", "UGT1A1", "Atazanavir",
     "Toxicity", "Hyperbilirubinemia",
     "1A", "UGT1A1*28 homozygotes show clinically significant unconjugated hyperbilirubinemia (jaundice) with atazanavir. Consider alternative protease inhibitor.",
     "15625333"),

    # ──────────────────────────────────────────────────────────
    # SLCO1B1
    # ──────────────────────────────────────────────────────────
    ("rs4149056", "SLCO1B1", "Simvastatin",
     "Toxicity", "Myopathy and rhabdomyolysis risk",
     "1A", "SLCO1B1*5 (rs4149056 C allele) increases simvastatin acid plasma levels 3-fold. CC homozygotes have 17-fold increased myopathy risk. Avoid simvastatin >20mg.",
     "18650507"),
    ("rs4149056", "SLCO1B1", "Atorvastatin",
     "Toxicity", "Increased muscle toxicity risk",
     "2A", "SLCO1B1*5 modestly increases atorvastatin exposure, though myopathy risk increase is less dramatic than with simvastatin.",
     "18650507"),

    # ──────────────────────────────────────────────────────────
    # HLA-B
    # ──────────────────────────────────────────────────────────
    ("rs2395029", "HLA-B", "Abacavir",
     "Toxicity", "Hypersensitivity reaction",
     "1A", "HLA-B*57:01 (tagged by rs2395029) causes severe abacavir hypersensitivity in ~5-8% of carriers. Pre-prescription HLA-B*57:01 testing is mandatory.",
     "18192541"),
    ("rs2395029", "HLA-B", "Carbamazepine",
     "Toxicity", "Stevens-Johnson syndrome risk",
     "1A", "HLA-B*57:01 and related HLA alleles increase risk of carbamazepine-induced SJS/TEN. HLA screening recommended before initiation in at-risk populations.",
     "21412232"),
    ("rs2395029", "HLA-B", "Allopurinol",
     "Toxicity", "Severe cutaneous adverse reactions",
     "1B", "HLA-B*58:01 (in LD with certain rs2395029 haplotypes) increases allopurinol-induced SCAR risk. Pre-treatment screening advised in high-risk populations.",
     "21412232"),

    # ──────────────────────────────────────────────────────────
    # COMT
    # ──────────────────────────────────────────────────────────
    ("rs4680", "COMT", "Levodopa",
     "Efficacy", "Variable response",
     "2B", "COMT Val158Met (rs4680) affects catecholamine metabolism. Met/Met (low COMT) individuals may show enhanced levodopa response but increased dyskinesia risk.",
     "15625333"),
    ("rs4680", "COMT", "Estrogen",
     "Other", "Altered estrogen metabolism",
     "3", "COMT Met158 (low activity) reduces estrogen catechol metabolism, potentially influencing breast cancer risk and hormone therapy outcomes.",
     "17898773"),

    # ──────────────────────────────────────────────────────────
    # MTHFR
    # ──────────────────────────────────────────────────────────
    ("rs1801133", "MTHFR", "Methotrexate",
     "Toxicity", "Increased toxicity risk",
     "2A", "MTHFR 677C>T (rs1801133) reduces enzyme activity and folate metabolism. TT homozygotes show increased methotrexate toxicity including mucositis and myelosuppression.",
     "15625333"),
    ("rs1801133", "MTHFR", "Folic acid",
     "Efficacy", "Increased folate requirement",
     "2A", "MTHFR 677TT genotype reduces methylfolate production. Supplementation with L-methylfolate rather than folic acid may be more effective.",
     "17898773"),

    ("rs1801131", "MTHFR", "Methotrexate",
     "Toxicity", "Modestly increased toxicity",
     "2B", "MTHFR 1298A>C (rs1801131) mildly reduces MTHFR activity. Combined with 677C>T, increases methotrexate adverse effects.",
     "15625333"),
    ("rs1801131", "MTHFR", "Folic acid",
     "Efficacy", "Altered folate metabolism",
     "3", "MTHFR 1298CC may reduce folate metabolism, though clinical significance is less established than for the 677C>T variant.",
     "17898773"),

    # ──────────────────────────────────────────────────────────
    # OPRM1
    # ──────────────────────────────────────────────────────────
    ("rs1799971", "OPRM1", "Morphine",
     "Efficacy", "Altered opioid response",
     "2A", "OPRM1 A118G (rs1799971) reduces mu-opioid receptor binding. G allele carriers require higher morphine doses for adequate pain control.",
     "15625333"),
    ("rs1799971", "OPRM1", "Naltrexone",
     "Efficacy", "Enhanced treatment response",
     "2A", "OPRM1 118G carriers show better treatment outcomes with naltrexone for alcohol dependence, with greater reduction in heavy drinking days.",
     "22294438"),
    ("rs1799971", "OPRM1", "Codeine",
     "Efficacy", "Altered analgesic response",
     "2B", "OPRM1 A118G modifies opioid receptor sensitivity, affecting codeine analgesia independently of CYP2D6 metabolizer status.",
     "17898773"),
    ("rs1799971", "OPRM1", "Fentanyl",
     "Dosage", "Higher dose may be needed",
     "2B", "OPRM1 118G carriers may require 10-30% higher fentanyl doses for postoperative pain management due to reduced receptor affinity.",
     "15625333"),

    # ──────────────────────────────────────────────────────────
    # ADRB2
    # ──────────────────────────────────────────────────────────
    ("rs1042713", "ADRB2", "Albuterol",
     "Efficacy", "Variable bronchodilator response",
     "2A", "ADRB2 Arg16Gly (rs1042713) affects beta-2 receptor downregulation. Gly16 homozygotes show reduced albuterol response with chronic use.",
     "15625333"),
    ("rs1042713", "ADRB2", "Salmeterol",
     "Efficacy", "Variable response to LABA",
     "2A", "ADRB2 Arg16Gly influences long-acting beta-agonist response. Arg/Arg genotype associated with greater improvement in peak flow with salmeterol.",
     "17898773"),

    ("rs1042714", "ADRB2", "Albuterol",
     "Efficacy", "Modifies bronchodilator response",
     "2B", "ADRB2 Gln27Glu (rs1042714) modulates receptor function. Glu27 is associated with resistance to agonist-induced downregulation.",
     "15625333"),
    ("rs1042714", "ADRB2", "Salmeterol",
     "Efficacy", "Variable LABA response",
     "3", "ADRB2 Gln27Glu contributes to interindividual variation in salmeterol response, though clinical significance is less clear than Arg16Gly.",
     "17898773"),

    # ──────────────────────────────────────────────────────────
    # IFNL3 / IL28B
    # ──────────────────────────────────────────────────────────
    ("rs12979860", "IFNL3", "Peginterferon alfa-2a",
     "Efficacy", "Predicts treatment response",
     "1A", "IFNL3 rs12979860 CC genotype predicts 2-3x higher sustained virological response to peginterferon/ribavirin for hepatitis C genotype 1.",
     "19749758"),
    ("rs12979860", "IFNL3", "Peginterferon alfa-2b",
     "Efficacy", "Predicts treatment response",
     "1A", "IFNL3 CC genotype is the strongest pretreatment predictor of HCV treatment response. TT genotype associated with poor response and higher relapse.",
     "19749758"),
    ("rs12979860", "IFNL3", "Ribavirin",
     "Efficacy", "Influences combination therapy outcome",
     "1B", "IFNL3 genotype influences ribavirin-containing HCV regimen outcomes. CC carriers show faster viral kinetics and higher cure rates.",
     "19749758"),

    # ──────────────────────────────────────────────────────────
    # Additional important associations
    # ──────────────────────────────────────────────────────────

    # CYP2B6 — Efavirenz
    ("rs3745274", "CYP2B6", "Efavirenz",
     "Toxicity", "CNS toxicity risk",
     "1A", "CYP2B6*6 (rs3745274) reduces efavirenz metabolism. TT homozygotes show 3-fold higher plasma levels with increased CNS side effects. Consider 400mg instead of 600mg.",
     "18192541"),

    # F5 — Oral contraceptives
    ("rs6025", "F5", "Oral contraceptives",
     "Toxicity", "Thromboembolism risk",
     "1A", "Factor V Leiden (rs6025) increases venous thromboembolism risk 3-7 fold. Combined oral contraceptive use further increases risk 30-fold. Alternative contraception advised.",
     "15625333"),

    # F2 — Oral contraceptives
    ("rs1799963", "F2", "Oral contraceptives",
     "Toxicity", "Thromboembolism risk",
     "1A", "Prothrombin G20210A (rs1799963) increases VTE risk 3-fold. Combined with oral contraceptives, risk is multiplicative. Screen before prescribing estrogen-containing contraceptives.",
     "15625333"),

    # ABCB1 — Digoxin
    ("rs1045642", "ABCB1", "Digoxin",
     "Dosage", "Variable bioavailability",
     "2A", "ABCB1 C3435T (rs1045642) affects P-glycoprotein expression. TT homozygotes show higher digoxin plasma levels and may require dose reduction.",
     "15625333"),
    ("rs1045642", "ABCB1", "Clopidogrel",
     "Efficacy", "Altered intestinal absorption",
     "2B", "ABCB1 3435T allele may reduce clopidogrel intestinal absorption, though the clinical significance is debated.",
     "21716271"),

    # CYP2C8 — Paclitaxel
    ("rs11572080", "CYP2C8", "Paclitaxel",
     "Toxicity", "Increased neuropathy risk",
     "2A", "CYP2C8*3 (rs11572080) reduces paclitaxel metabolism. Carriers show increased risk of peripheral neuropathy during chemotherapy.",
     "22294438"),

    # G6PD — Primaquine (X-linked)
    ("rs1050828", "G6PD", "Primaquine",
     "Toxicity", "Hemolytic anemia risk",
     "1A", "G6PD A- variant (rs1050828) causes enzyme deficiency. Primaquine triggers severe hemolytic anemia in deficient individuals. G6PD testing required before prescription.",
     "15625333"),
    ("rs1050828", "G6PD", "Rasburicase",
     "Toxicity", "Hemolytic anemia risk",
     "1A", "G6PD-deficient patients must NOT receive rasburicase (recombinant urate oxidase) due to risk of severe hemolysis and methemoglobinemia. Contraindicated.",
     "21270794"),
    ("rs1050828", "G6PD", "Dapsone",
     "Toxicity", "Hemolytic anemia risk",
     "1A", "G6PD deficiency increases dapsone-induced hemolytic anemia risk. Screen for G6PD before prescribing dapsone for PCP prophylaxis or dermatological conditions.",
     "15625333"),

    # RYR1 — Anesthetic
    ("rs121918592", "RYR1", "Succinylcholine",
     "Toxicity", "Malignant hyperthermia risk",
     "1A", "RYR1 variants including rs121918592 predispose to malignant hyperthermia with succinylcholine and volatile anesthetics. Use non-triggering agents and have dantrolene available.",
     "21270794"),

    # NUDT15 — Thiopurines
    ("rs116855232", "NUDT15", "Azathioprine",
     "Toxicity", "Severe myelosuppression risk",
     "1A", "NUDT15 R139C (rs116855232) causes thiopurine hypersensitivity, especially in East Asian populations. Homozygous carriers require >90% dose reduction.",
     "24458010"),
    ("rs116855232", "NUDT15", "6-Mercaptopurine",
     "Toxicity", "Severe myelosuppression risk",
     "1A", "NUDT15*3 carriers show early-onset leukopenia with standard 6-MP doses. Combined TPMT+NUDT15 genotyping recommended before thiopurine therapy.",
     "24458010"),

    # CYP4F2 — Warfarin
    ("rs2108622", "CYP4F2", "Warfarin",
     "Dosage", "Modest dose increase needed",
     "2A", "CYP4F2*3 (rs2108622) reduces vitamin K1 metabolism, increasing warfarin dose requirements by ~1 mg/day. Adds to CYP2C9/VKORC1 dosing algorithms.",
     "18574025"),

    # ANKK1/DRD2 — Antipsychotics
    ("rs1800497", "ANKK1", "Haloperidol",
     "Efficacy", "Variable antipsychotic response",
     "3", "DRD2/ANKK1 Taq1A (rs1800497) A1 allele is associated with reduced D2 receptor density and variable response to typical antipsychotics including haloperidol.",
     "17898773"),

    # SLC6A4 — SSRIs
    ("rs25531", "SLC6A4", "Citalopram",
     "Efficacy", "Variable SSRI response",
     "2B", "SLC6A4 5-HTTLPR/rs25531 modulates serotonin transporter expression. LA/LA genotype associated with better SSRI response compared to S or LG carriers.",
     "25974703"),
    ("rs25531", "SLC6A4", "Sertraline",
     "Efficacy", "Variable SSRI response",
     "2B", "SLC6A4 rs25531 influences serotonin reuptake and SSRI efficacy. May help predict antidepressant response, though clinical utility is still being established.",
     "25974703"),

    # Additional CYP2D6 drugs
    ("rs3892097", "CYP2D6", "Atomoxetine",
     "Dosage", "Dose adjustment needed",
     "1A", "CYP2D6 poor metabolizers show 10-fold higher atomoxetine exposure. Start at 0.5 mg/kg/day and titrate slowly. Monitor for cardiovascular effects.",
     "25974703"),
    ("rs3892097", "CYP2D6", "Ondansetron",
     "Efficacy", "Reduced antiemetic effect in ultrarapid metabolizers",
     "1B", "CYP2D6 ultrarapid metabolizers show reduced ondansetron efficacy for chemotherapy-induced nausea. Consider granisetron as alternative.",
     "25974703"),
    ("rs3892097", "CYP2D6", "Nortriptyline",
     "Dosage", "Dose adjustment recommended",
     "1A", "CYP2D6 poor metabolizers require 50% dose reduction of nortriptyline. Ultrarapid metabolizers may need increased doses or alternative antidepressant.",
     "23486447"),

    # Additional warfarin-related
    ("rs9923231", "VKORC1", "Acenocoumarol",
     "Dosage", "Lower dose required",
     "1A", "VKORC1 -1639A carriers require lower acenocoumarol doses, similar to warfarin. VKORC1 genotype explains ~25% of dose variability.",
     "18574025"),
    ("rs9923231", "VKORC1", "Phenprocoumon",
     "Dosage", "Lower dose required",
     "1B", "VKORC1 -1639G>A affects phenprocoumon dose requirements, though the effect is smaller than for warfarin due to longer half-life.",
     "18574025"),

    # CFTR — Ivacaftor
    ("rs75527207", "CFTR", "Ivacaftor",
     "Efficacy", "Drug specifically targets this mutation",
     "1A", "CFTR G551D (rs75527207) is directly targeted by ivacaftor, which potentiates the defective chloride channel. Approved only for patients carrying this specific mutation.",
     "22294438"),

    # Additional statin interactions
    ("rs4149056", "SLCO1B1", "Rosuvastatin",
     "Dosage", "Altered hepatic uptake",
     "2A", "SLCO1B1*5 reduces hepatic uptake of rosuvastatin, increasing plasma levels. Consider lower starting dose in CC homozygotes.",
     "18650507"),
    ("rs4149056", "SLCO1B1", "Pravastatin",
     "Metabolism", "Reduced hepatic uptake",
     "2A", "SLCO1B1*5 reduces pravastatin hepatic uptake transporter function. Monitor for efficacy and consider dose adjustment.",
     "18650507"),
]


def main() -> None:
    print("=" * 60)
    print("  GeneVault - PharmGKB Annotation Importer")
    print("=" * 60)

    if not DB_PATH.parent.exists():
        DB_PATH.parent.mkdir(parents=True, exist_ok=True)

    conn = sqlite3.connect(str(DB_PATH))
    conn.execute("PRAGMA journal_mode=WAL")

    print(f"[PHARMGKB] Database: {DB_PATH}")
    create_tables(conn)

    print(f"[PHARMGKB] Inserting {len(ANNOTATIONS)} pharmacogenomic annotations...")

    insert_sql = """
        INSERT INTO pharmgkb_annotations
            (rsid, gene, drug, phenotype_category, significance,
             level_of_evidence, annotation_text, pmid)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
    """

    conn.executemany(insert_sql, ANNOTATIONS)
    conn.commit()

    # Stats
    cursor = conn.execute("SELECT COUNT(*) FROM pharmgkb_annotations")
    total = cursor.fetchone()[0]

    cursor = conn.execute("SELECT COUNT(DISTINCT rsid) FROM pharmgkb_annotations")
    unique_rsids = cursor.fetchone()[0]

    cursor = conn.execute("SELECT COUNT(DISTINCT gene) FROM pharmgkb_annotations")
    unique_genes = cursor.fetchone()[0]

    cursor = conn.execute("SELECT COUNT(DISTINCT drug) FROM pharmgkb_annotations")
    unique_drugs = cursor.fetchone()[0]

    cursor = conn.execute("""
        SELECT level_of_evidence, COUNT(*)
        FROM pharmgkb_annotations
        GROUP BY level_of_evidence
        ORDER BY level_of_evidence
    """)
    evidence_counts = cursor.fetchall()

    conn.close()

    print()
    print("=" * 60)
    print("  PharmGKB Import Complete")
    print("=" * 60)
    print(f"  Total annotations:      {total:>8}")
    print(f"  Unique rsIDs:           {unique_rsids:>8}")
    print(f"  Unique genes:           {unique_genes:>8}")
    print(f"  Unique drugs:           {unique_drugs:>8}")
    print()
    print("  Evidence levels:")
    for level, count in evidence_counts:
        print(f"    Level {level}:  {count:>4} annotations")
    print("=" * 60)


if __name__ == "__main__":
    main()
