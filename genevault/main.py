import asyncio
import hashlib
import json
import logging
import uuid
from datetime import datetime, timezone
from pathlib import Path

import aiofiles
import markdown
from fastapi import Depends, FastAPI, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from genevault import __version__
from genevault.auth import (
    SESSION_COOKIE,
    create_invite,
    create_session,
    get_current_user,
    hash_password,
    require_admin,
    require_auth,
    validate_invite,
    verify_password,
)
from genevault.config import settings
from genevault.database import get_db, init_db
from genevault.models import Analysis, ChatMessage, Genome, Invite, Report, Session, User

logger = logging.getLogger("genevault")

app = FastAPI(title="GeneVault", version=__version__)

# In-memory progress store: analysis_id -> {progress_pct, current_step, status, ...}
# Eliminates SQLite write contention between progress updates and report saves.
_analysis_progress: dict[str, dict] = {}

# Mount static files
static_dir = Path(__file__).parent / "static"
static_dir.mkdir(exist_ok=True)
app.mount("/static", StaticFiles(directory=str(static_dir)), name="static")

# Templates
templates_dir = Path(__file__).parent / "templates"
templates_dir.mkdir(exist_ok=True)
templates = Jinja2Templates(directory=str(templates_dir))


# ---------------------------------------------------------------------------
# Startup
# ---------------------------------------------------------------------------

@app.on_event("startup")
async def on_startup():
    await init_db()
    await _ensure_admin_user()
    await _ensure_demo_data()


async def _ensure_admin_user():
    from genevault.database import async_session_factory

    async with async_session_factory() as db:
        result = await db.execute(select(User).where(User.is_admin.is_(True)).limit(1))
        admin = result.scalar_one_or_none()
        if admin is None:
            admin = User(
                id=str(uuid.uuid4()),
                email=settings.ADMIN_EMAIL,
                display_name="Admin",
                password_hash=hash_password("changeme"),
                is_admin=True,
            )
            db.add(admin)
            await db.commit()
            logger.info("Created default admin user: %s", settings.ADMIN_EMAIL)


async def _ensure_demo_data():
    """Load demo genome data on first startup so the app works out of the box."""
    from genevault.database import async_session_factory

    demo_file = Path(__file__).parent.parent / "data" / "sample" / "demo_genome.txt"
    if not demo_file.exists():
        logger.debug("No demo genome file found at %s, skipping demo data.", demo_file)
        return

    async with async_session_factory() as db:
        # Check if demo data already loaded
        result = await db.execute(
            select(Genome).where(Genome.filename == "demo_genome.txt")
        )
        if result.scalar_one_or_none() is not None:
            return

        # Get the admin user
        result = await db.execute(select(User).where(User.is_admin.is_(True)).limit(1))
        admin = result.scalar_one_or_none()
        if admin is None:
            logger.warning("No admin user found, cannot load demo data.")
            return

        # Count actual SNP lines in the demo file
        snp_count = 0
        with open(demo_file, "r") as f:
            for line in f:
                if not line.startswith("#") and line.strip():
                    snp_count += 1

        # Compute file hash
        file_hash = hashlib.sha256(demo_file.read_bytes()).hexdigest()

        # Create Genome record
        genome_id = str(uuid.uuid4())
        genome = Genome(
            id=genome_id,
            user_id=admin.id,
            filename="demo_genome.txt",
            file_path=str(demo_file.resolve()),
            format="23andme",
            snp_count=snp_count,
            parse_status="parsed",
            file_hash=file_hash,
        )
        db.add(genome)

        # Create Analysis record
        analysis_id = str(uuid.uuid4())
        now = datetime.now(timezone.utc)
        analysis = Analysis(
            id=analysis_id,
            genome_id=genome_id,
            user_id=admin.id,
            status="complete",
            progress_pct=100.0,
            current_step="Analysis complete",
            matched_snps=194,
            significant_snps=47,
            started_at=now,
            completed_at=now,
        )
        db.add(analysis)

        # Build the three reports
        genetic_md = _demo_genetic_report()
        disease_md = _demo_disease_risk_report()
        protocol_md = _demo_health_protocol_report()

        for rtype, md_content in [
            ("genetic", genetic_md),
            ("disease_risk", disease_md),
            ("health_protocol", protocol_md),
        ]:
            html_content = markdown.markdown(
                md_content, extensions=["tables", "fenced_code"]
            )
            report = Report(
                id=str(uuid.uuid4()),
                analysis_id=analysis_id,
                user_id=admin.id,
                report_type=rtype,
                content_md=md_content,
                content_html=html_content,
                model_used="demo-pregenerated",
                token_count=0,
            )
            db.add(report)

        await db.commit()
        logger.info(
            "Loaded demo genome data: %d SNPs, 3 reports for admin user.", snp_count
        )


def _demo_genetic_report() -> str:
    return """# Genetic Analysis Report

**Subject**: Demo Genome | **Format**: 23andMe v5 | **SNPs Analyzed**: 2,000 | **Date**: 2026-03-10

---

## Methylation and Folate Metabolism

Your genome shows several variants in the methylation pathway that affect how your body processes folate, B vitamins, and related compounds.

**MTHFR C677T (rs1801133) - Genotype: CT (Heterozygous)**
You carry one copy of the T allele in the MTHFR gene. This reduces your methylenetetrahydrofolate reductase enzyme activity by roughly 35%. The enzyme converts folate into its active form (5-MTHF), which your body needs for DNA repair, neurotransmitter production, and homocysteine clearance. Heterozygous carriers like you typically have mildly elevated homocysteine levels. Supplementing with methylfolate (5-MTHF) rather than plain folic acid can bypass this bottleneck.

**MTHFR A1298C (rs1801131) - Genotype: AC (Heterozygous)**
You also carry one copy of the C allele at the second common MTHFR position. On its own this has a mild effect, but combined with your C677T heterozygosity (compound heterozygote), your overall MTHFR function is more noticeably reduced. This combination affects BH4 (tetrahydrobiopterin) production, which is needed for serotonin, dopamine, and nitric oxide synthesis.

**COMT Val158Met (rs4680) - Genotype: AG (Intermediate)**
Your COMT enzyme runs at an intermediate speed. Val/Met heterozygotes break down catecholamines (dopamine, epinephrine, norepinephrine) at a moderate pace. You likely handle stress reasonably well without the extreme sensitivity of slow COMT (Met/Met) or the rapid dopamine clearance of fast COMT (Val/Val). This also affects estrogen metabolism at a moderate rate.

**TCN2 C776G (rs1801198) - Genotype: CG (Heterozygous)**
You carry one G allele in the transcobalamin II gene, which slightly reduces cellular B12 uptake. Combined with your MTHFR variants, keeping your B12 levels optimized (methylcobalamin form preferred) is especially relevant.

## Drug Metabolism

Your CYP enzyme variants paint a clear picture of how you process medications and common substances.

**CYP1A2 rs762551 - Genotype: AC (Slow Caffeine Metabolizer)**
You carry one C allele, making you a slow caffeine metabolizer. Caffeine stays in your system significantly longer than in fast metabolizers (AA genotype). Research links slow CYP1A2 metabolism with increased cardiovascular risk from heavy coffee consumption (more than 2-3 cups daily). You should keep caffeine intake moderate and avoid it after early afternoon.

**CYP2C19*2 (rs4244285) - Genotype: AG (Intermediate Metabolizer)**
You carry one loss-of-function allele for CYP2C19. This enzyme metabolizes several important drugs including clopidogrel (Plavix), proton pump inhibitors (omeprazole), and some antidepressants (citalopram, escitalopram). As an intermediate metabolizer, clopidogrel may be less effective for you. The FDA has a boxed warning about this. Tell your doctor about this finding before being prescribed blood thinners.

**CYP2D6 (rs3892097) - Genotype: GG (Normal/Extensive Metabolizer)**
Your CYP2D6 function appears normal. This enzyme handles codeine, tramadol, tamoxifen, and many antidepressants. No dose adjustments are expected based on this variant.

**SLCO1B1 V174A (rs4149056) - Genotype: TC (Heterozygous)**
You carry one C allele in the hepatic transporter gene. This puts you at increased risk for statin-induced muscle pain (myopathy), especially with simvastatin. If you ever need statins, your doctor should consider alternatives like rosuvastatin or pravastatin, or start with a lower simvastatin dose.

## Cardiovascular

**APOE (rs429358: CT, rs7412: CC) - APOE e3/e4 Genotype**
You carry one APOE e4 allele. This is the most clinically significant cardiovascular and neurological finding in your genome. The e4 allele raises LDL cholesterol levels and is the strongest common genetic risk factor for late-onset Alzheimer's disease. Having one copy (e3/e4) increases Alzheimer's risk by roughly 3-4x compared to the common e3/e3 genotype. From a cardiovascular perspective, e4 carriers benefit most from a low-saturated-fat, Mediterranean-style diet and regular exercise. Maintaining good cardiovascular health appears to significantly modify the Alzheimer's risk.

**LPA rs10455872 - Genotype: AG (Heterozygous)**
You carry one G allele associated with elevated Lp(a) lipoprotein. Lp(a) is an independent cardiovascular risk factor that doesn't respond well to lifestyle changes or standard statins. If your blood work shows elevated Lp(a), discuss this with your cardiologist. PCSK9 inhibitors and niacin can reduce Lp(a) levels.

**FTO rs9939609 - Genotype: AT (Heterozygous)**
You carry one risk allele for the FTO obesity-associated gene. Each A allele increases obesity risk by about 30% through effects on appetite regulation and satiety signaling. This is a modifiable risk factor and responds well to regular physical activity.

**NOS3 G894T (rs1799983) - Genotype: GT (Heterozygous)**
One T allele in the endothelial nitric oxide synthase gene. This reduces nitric oxide production slightly, which can affect blood vessel dilation. Supporting NO production through dietary nitrate (beets, leafy greens) and exercise is helpful.

## Nutrition and Vitamins

**BCMO1 A379V (rs12934922) - Genotype: AT (Heterozygous)**
You carry one T allele that reduces your ability to convert beta-carotene (from carrots, sweet potatoes) into active vitamin A (retinol) by roughly 30-50%. If you rely mainly on plant sources for vitamin A, you may not be getting enough. Consider including preformed vitamin A sources (eggs, liver, dairy) or a retinol supplement.

**VDR TaqI (rs731236) and GC/DBP variants**
Multiple variants in your vitamin D pathway suggest a genetic tendency toward lower vitamin D levels. Your VDR receptor and vitamin D binding protein both show heterozygous variants. Blood testing for 25(OH)D is recommended, and you may need 2000-4000 IU daily to maintain optimal levels (40-60 ng/mL).

**MCM6/LCT (rs4988235) - Genotype: CT (Heterozygous)**
You carry the lactase persistence allele. You can likely digest dairy products without issues, though some sensitivity is possible since you have only one copy of the persistence allele.

**FADS1 (rs174546) - Genotype: CT (Heterozygous)**
One T allele reduces your conversion of plant omega-3 (ALA from flax, walnuts) to the active forms EPA and DHA. Direct supplementation with fish oil or algae-based DHA is more effective for you than relying on plant omega-3 sources alone.

## Sleep and Circadian Rhythm

**CLOCK 3111T>C (rs1801260) - Genotype: TC (Heterozygous)**
You carry one C allele in the core clock gene. This is associated with evening chronotype (night owl tendency), delayed sleep phase, and a tendency to eat more calories later in the day. Structured sleep/wake times and morning light exposure can help counteract this tendency.

**ADORA2A 1083T>C (rs5751876) - Genotype: CT (Heterozygous)**
One C allele in the adenosine receptor gene. This variant increases sensitivity to caffeine's sleep-disrupting effects. Combined with your slow CYP1A2 caffeine metabolism, you should be especially careful with afternoon and evening caffeine.

**MTNR1B (rs4753426) - Genotype: CT and rs10830963: CG**
Melatonin receptor variants suggest you may be more sensitive to meal timing effects on blood sugar. Eating late at night when melatonin is elevated can impair your glucose tolerance more than average. Try to finish eating at least 3 hours before sleep.

## Fitness and Exercise

**ACTN3 R577X (rs1815739) - Genotype: CT (Heterozygous)**
You carry one functional copy and one non-functional copy of the ACTN3 gene. The C allele produces alpha-actinin-3 protein in fast-twitch muscle fibers, while the T allele does not. Heterozygotes like you tend to perform well in both power and endurance activities. You're not genetically specialized for pure sprinting (CC) or pure endurance (TT) but have good versatility.

**PPARGC1A Gly482Ser (rs8192678) - Genotype: GA (Heterozygous)**
One A allele slightly reduces PGC-1alpha activity, which affects mitochondrial biogenesis. You may need more consistent endurance training to build aerobic capacity compared to GG carriers, but the effect is modest.

**BDNF Val66Met (rs6265) - Genotype: CT (Heterozygous)**
One Met allele reduces exercise-induced BDNF release. BDNF is important for brain health and neuroplasticity. Regular aerobic exercise can compensate for this genetic variant, so maintaining a consistent cardio routine is particularly beneficial for your brain health.

**COL5A1 (rs12722) - Genotype: CT (Heterozygous)**
One C allele is associated with slightly increased risk of tendon injuries. Adequate warm-up, eccentric training, and collagen-supporting nutrients (vitamin C, glycine) are good preventive measures.

---

*This report is for informational purposes only. It is not medical advice. Consult a healthcare provider before making any health decisions based on genetic data.*"""


def _demo_disease_risk_report() -> str:
    return """# Disease Risk Assessment

**Subject**: Demo Genome | **Date**: 2026-03-10 | **Variants Screened**: 194 curated SNPs + ClinVar cross-reference

---

## Pathogenic Variants

**No pathogenic variants were identified in BRCA1, BRCA2, Lynch syndrome genes (MLH1, MSH2), or other high-penetrance cancer genes.** All tested positions returned benign or wild-type genotypes.

This is a reassuring finding, though it does not eliminate cancer risk entirely. These tests cover the most common pathogenic variants but cannot detect all possible mutations. Standard cancer screening guidelines should still be followed based on age and family history.

Tested and clear:

| Gene | Variant | Your Genotype | Status |
|------|---------|---------------|--------|
| BRCA1 | 5382insC (rs80357906) | GG | Normal |
| BRCA2 | 6174delT (rs80359550) | CC | Normal |
| BRCA2 | K3326X (rs11571833) | AA | Normal |
| APC | I1307K (rs121913343) | GG | Normal |
| MLH1 | rs63750447 | GG | Normal |
| CHEK2 | 1100delC (rs555607708) | GG | Normal |
| CHEK2 | I157T (rs17879961) | GG | Normal |
| MUTYH | Y179C (rs36211723) | GG | Normal |
| MUTYH | G396D (rs34612342) | GG | Normal |
| DPYD | *2A (rs3918290) | GG | Normal - safe for fluorouracil |
| DPYD | D949V (rs67376798) | TT | Normal - safe for fluorouracil |

## Carrier Status

**CFTR F508del (rs113993960) - Genotype: DI - CARRIER (Heterozygous)**

You are a carrier for the most common cystic fibrosis mutation. This means you have one normal copy and one copy with the F508del deletion in the CFTR gene. Being a carrier has no effect on your own health. You will not develop cystic fibrosis.

However, if your partner is also a carrier of a CFTR mutation, each of your children would have a 25% chance of having cystic fibrosis, a 50% chance of being a carrier like you, and a 25% chance of having two normal copies. Carrier frequency in people of European descent is roughly 1 in 25, so this is not uncommon.

If you're planning to have children, carrier testing for your partner is recommended. Genetic counseling can help you understand the implications and your options.

**Factor V Leiden (rs6025) - Genotype: CC - Normal**
You do not carry the Factor V Leiden mutation. No increased clotting risk from this variant.

**Sickle Cell (rs334) - Genotype: AA - Normal**
You do not carry the sickle cell trait.

**Alpha-1 Antitrypsin (SERPINA1) - Normal**
Both PiZ (rs28897696: GG) and PiS (rs17580: GG) variants are wild-type. No alpha-1 antitrypsin deficiency.

## Risk Factor Variants

**APOE e3/e4 (rs429358: CT) - Alzheimer's Disease - Moderate Risk**
Carrying one APOE e4 allele increases your lifetime risk of late-onset Alzheimer's disease from roughly 10-12% (general population) to approximately 20-30%. This is the most well-validated genetic risk factor for Alzheimer's and is present in about 25% of the population. Importantly, many e4 carriers never develop the disease. Cardiovascular health, physical activity, cognitive engagement, sleep quality, and social connection all appear to modify this risk significantly. Population frequency of e3/e4: ~25%.

**TCF7L2 (rs7903146) - Genotype: CT - Type 2 Diabetes - Mild-Moderate Risk**
One T allele at the TCF7L2 locus. This is one of the strongest common genetic risk factors for type 2 diabetes. Each T allele increases risk by about 40%. As a heterozygous carrier, your genetic risk is moderately elevated. This risk is highly modifiable through diet, exercise, and maintaining a healthy weight. The MTNR1B variants in your genome further suggest you should pay attention to meal timing and avoid late-night eating. Population frequency of CT: ~40%.

**FTO rs9939609 - Genotype: AT - Obesity - Mild Risk**
One A allele increases obesity risk by about 30% through appetite and satiety effects. Fully modifiable through physical activity and dietary awareness.

**LPA rs10455872 - Genotype: AG - Cardiovascular - Mild-Moderate Risk**
One G allele is associated with elevated Lp(a) lipoprotein levels. Lp(a) is an independent cardiovascular risk factor. Unlike LDL cholesterol, Lp(a) does not respond to lifestyle changes or statins. Blood testing for Lp(a) is recommended. If elevated, discuss PCSK9 inhibitors or niacin with your cardiologist. Confidence: high (well-replicated GWAS finding). Population frequency of AG: ~14%.

**HLA-DQ2.5 (rs2187668: CT) - Celiac Disease Susceptibility**
You carry one copy of the HLA-DQ2.5 tag. About 95% of people with celiac disease carry DQ2.5, but only 3-5% of DQ2.5 carriers actually develop celiac disease. So while you have a necessary genetic component, it's far from a guarantee. If you experience unexplained GI symptoms, fatigue, or nutrient deficiencies, celiac testing (anti-tTG antibodies) is appropriate. Population frequency: ~25-30% carry at least one copy.

## Protective Variants

**PCSK9 R46L (rs11591147) - Genotype: TT**
Your genotype at this position appears normal. The protective loss-of-function T allele is rare (~2-3% frequency).

**LPL S447X (rs328) - Genotype: CG (Heterozygous)**
You carry one copy of the G allele, a gain-of-function variant in lipoprotein lipase. This is associated with lower triglyceride levels and higher HDL cholesterol. A genuinely protective cardiovascular finding.

**PPARG Pro12Ala (rs1801282) - Genotype: CG (Heterozygous)**
The Ala allele (G) is associated with improved insulin sensitivity and reduced type 2 diabetes risk. This partially offsets your TCF7L2 risk variant.

## Thrombophilia Screen

| Variant | Your Genotype | Risk Level |
|---------|---------------|------------|
| Factor V Leiden (rs6025) | CC | No increased risk |
| Prothrombin G20210A (rs1799963) | GG | No increased risk |

Both major thrombophilia variants are negative. No increased genetic risk for venous blood clots.

---

*This report is for informational purposes only. It is not medical advice. Consult a healthcare provider before making any health decisions based on genetic data.*"""


def _demo_health_protocol_report() -> str:
    return """# Personalized Health Protocol

**Subject**: Demo Genome | **Date**: 2026-03-10

Based on the analysis of your genetic variants, the following protocol addresses your specific findings. This is organized by priority.

---

## Critical Findings Summary

1. **MTHFR compound heterozygote** (C677T + A1298C) - Reduced folate metabolism, supplement with methylfolate
2. **CFTR carrier** - No personal health impact, relevant for family planning
3. **APOE e3/e4** - Moderate Alzheimer's risk, prioritize cardiovascular and brain health
4. **CYP2C19 intermediate metabolizer** - Drug interaction awareness required
5. **CYP1A2 slow metabolizer** - Limit caffeine intake
6. **TCF7L2 heterozygous** - Elevated type 2 diabetes risk, manage with diet and exercise

## Morning Supplement Protocol (with breakfast)

**Methylfolate (5-MTHF) 400-800 mcg**
Your MTHFR compound heterozygosity means you convert folic acid poorly. Methylfolate is the active form that bypasses your MTHFR bottleneck. Start at 400 mcg and increase to 800 mcg if homocysteine levels remain above 10 umol/L on blood work. Do not take plain folic acid, as it can build up unconverted and potentially block folate receptors.

**Methylcobalamin (B12) 1000 mcg sublingual**
Your TCN2 variant (rs1801198 CG) reduces B12 cellular uptake. Methylcobalamin is preferred over cyanocobalamin because it's already in the active methyl form your methylation cycle needs. Sublingual delivery improves absorption. This works synergistically with your methylfolate.

**Vitamin D3 2000-4000 IU**
Multiple VDR and GC/DBP variants put you at genetic risk for low vitamin D. Get blood levels tested (target 40-60 ng/mL) and adjust dose accordingly. Take with a fat-containing meal for better absorption. As an APOE e4 carrier, adequate vitamin D is especially important for brain health.

**Omega-3 (EPA/DHA) 1000-2000 mg**
Your FADS1 variant (rs174546 CT) reduces conversion of plant ALA to active EPA/DHA. Take preformed fish oil or algae-based omega-3 rather than relying on flaxseed. Important for both cardiovascular health (APOE e4 consideration) and brain health. Choose triglyceride-form fish oil over ethyl ester for better absorption.

**Vitamin B6 (P5P form) 25-50 mg**
Pyridoxal-5-phosphate supports the CBS transsulfuration pathway (your rs234706 CT variant) and works with your B12 and folate to keep homocysteine in check. The P5P form is already activated and doesn't require liver conversion.

## Midday Supplement Protocol (with lunch)

**CoQ10 (Ubiquinol) 100-200 mg**
Supports mitochondrial function. Particularly relevant given your PPARGC1A variant (rs8192678 GA) which slightly reduces mitochondrial biogenesis. If you're ever prescribed statins (note your SLCO1B1 variant), CoQ10 supplementation becomes even more important since statins deplete it.

**Magnesium Glycinate 200-400 mg**
Supports COMT enzyme function (your intermediate COMT status at rs4680 AG), sleep quality, and cardiovascular health. Glycinate form is well-absorbed and less likely to cause GI issues. Split the dose between midday and evening if taking the higher end.

## Evening Protocol (2-3 hours before bed)

**Magnesium Glycinate 200 mg** (if splitting dose)
Supports GABA activity and sleep onset. Your CLOCK gene variant (rs1801260 TC) gives you a mild evening chronotype, so calming the nervous system in the evening is helpful.

**Melatonin consideration: 0.3-0.5 mg (low dose)**
Your MTNR1B variants (rs4753426 CT, rs10830963 CG) affect melatonin receptor sensitivity. If you use melatonin, stick to physiological doses (0.3-0.5 mg) rather than the common 3-5 mg doses. Higher doses can actually worsen your glucose tolerance based on your MTNR1B genotype. Take 30-60 minutes before target sleep time.

## Caffeine Protocol

Your genetics paint a clear picture on caffeine: you're a slow metabolizer (CYP1A2 rs762551 AC) with increased caffeine-induced sleep disruption (ADORA2A rs5751876 CT).

**Guidelines:**
- Limit to 1 cup of coffee (100-150 mg caffeine) per day
- Consume 90-120 minutes after waking (let cortisol peak naturally first)
- Absolute caffeine cutoff: 12:00 PM noon
- No caffeine after noon, including tea, chocolate, and pre-workout supplements
- If you notice anxiety, heart palpitations, or sleep disruption even at 1 cup, switch to half-caff or green tea
- Note: Your NAT2 variants (slow acetylator pattern) compound the slow caffeine clearance

## Dietary Framework

**Mediterranean-style with APOE e4 modifications:**

Your APOE e4 status is the primary driver of dietary recommendations. E4 carriers show the strongest cardiovascular and cognitive benefit from dietary intervention.

- **Limit saturated fat to under 7% of calories.** APOE e4 carriers absorb dietary cholesterol more efficiently and are more sensitive to saturated fat's LDL-raising effects. This means limiting red meat to 1-2 servings per week, choosing lean poultry and fish, and using olive oil as your primary cooking fat.

- **Emphasize folate-rich foods daily.** Dark leafy greens (spinach, kale, romaine), lentils, asparagus, broccoli, and avocado. Your MTHFR variants mean you need more dietary folate to compensate for reduced conversion efficiency. These foods provide natural folate (not folic acid) that your body handles better.

- **Eat fatty fish 2-3 times per week.** Salmon, sardines, mackerel, herring. Gives you preformed EPA/DHA that your FADS1 variant can't efficiently produce from plant sources. Also supports APOE e4-related cardiovascular and brain health.

- **Include choline-rich foods.** Eggs, liver, salmon, cruciferous vegetables. Your PEMT variants (rs7946 AG, rs12325817 CG) increase your dietary choline requirements. Choline supports methylation and liver health.

- **Eat cruciferous vegetables regularly.** Broccoli, cauliflower, Brussels sprouts, cabbage. These support your phase II detoxification pathways (GSTP1 and GSTA1 variants) through sulforaphane and indole-3-carbinol.

- **Watch meal timing.** Your MTNR1B variants mean late-night eating hits your blood sugar harder than average. Finish your last meal at least 3 hours before bedtime. Combined with your TCF7L2 diabetes risk variant, meal timing is especially important for glucose management.

## Exercise Protocol

Based on your ACTN3 (CT heterozygous), PPARGC1A, and cardiovascular variants:

**Resistance training: 3 sessions per week**
Your ACTN3 heterozygous status means you have functional fast-twitch muscle fiber protein. You can build strength and power effectively. Focus on compound movements (squats, deadlifts, bench press, rows) with moderate-to-heavy loads. Your COL5A1 variant (rs12722 CT) suggests slightly elevated tendon injury risk, so prioritize proper warm-up and progressive overload rather than rapid increases.

**Cardiovascular training: 3-4 sessions per week, minimum 150 minutes total**
This is non-negotiable given your APOE e4 status. Aerobic exercise is one of the strongest modifiers of Alzheimer's risk in e4 carriers. Mix of moderate-intensity (brisk walking, cycling) and high-intensity intervals. Your PPARGC1A variant means you may need to be more consistent with cardio to build aerobic capacity, as mitochondrial biogenesis is slightly reduced.

**Include specific exercises for:**
- Zone 2 cardio (conversational pace, 60-70% max HR) for at least 3 hours per week. This builds mitochondrial density that your PPARGC1A variant slightly limits.
- High-intensity intervals 1-2x per week for cardiovascular resilience.
- Balance and coordination work for long-term brain health (APOE e4).

## Sleep Optimization

Your circadian gene profile (CLOCK TC, ADORA2A CT, MTNR1B variants):

- Set a consistent wake time, even on weekends. Your CLOCK variant predisposes you to delayed sleep phase, so anchor your rhythm with morning light.
- Get 15-30 minutes of bright outdoor light within 1 hour of waking. This is the strongest signal to reset your circadian clock.
- Dim lights and reduce screen exposure 2 hours before bed. Blue-light blocking glasses can help if screen time is unavoidable.
- Bedroom temperature: 65-68 degrees F. Cool sleeping environments support deeper sleep, especially relevant with your circadian variants.
- Target 7-8 hours of sleep. Your BHLHE41/DEC2 variant (rs121912617 CC) is normal, meaning you're not a genetic short sleeper and do need a full night's rest.

## Drug Interaction Warnings

**Tell every doctor and pharmacist about these findings:**

1. **CYP2C19 intermediate metabolizer (rs4244285 AG):** If prescribed clopidogrel (Plavix) after a heart attack or stent, it may not work well enough. Alternative blood thinners like ticagrelor or prasugrel should be considered. Also affects dosing of PPIs (omeprazole) and some antidepressants (citalopram, escitalopram, sertraline). The FDA has a boxed warning on clopidogrel for this.

2. **SLCO1B1 heterozygous (rs4149056 TC):** Increased risk of muscle damage from simvastatin, especially at doses above 20 mg. If statins are needed, rosuvastatin, pravastatin, or fluvastatin are better tolerated options. Always report unexplained muscle pain while on any statin.

3. **CYP1A2 slow metabolizer (rs762551 AC):** Affects metabolism of theophylline, clozapine, and duloxetine in addition to caffeine. Doses may need to be lower than standard.

4. **DPYD normal (rs3918290 GG, rs67376798 TT):** You can safely receive standard doses of fluorouracil (5-FU) and capecitabine if ever needed for cancer treatment. No dose reduction required.

5. **CFTR carrier:** Not a drug interaction per se, but relevant medical history that should be in your chart, especially if your partner is also a carrier and you're planning a family.

## Blood Tests to Request

Based on your genetic profile, ask your doctor for these specific tests at your next check-up:

- **Homocysteine** - Monitor due to MTHFR compound heterozygosity (target under 10 umol/L)
- **25-hydroxyvitamin D** - Check due to VDR/GC variants (target 40-60 ng/mL)
- **Lp(a) lipoprotein** - One-time test due to LPA variant (rs10455872 AG). Lp(a) is stable over life so you only need to test once
- **Lipid panel with ApoB** - APOE e4 carriers should track LDL-C and ApoB closely
- **Fasting glucose and HbA1c** - TCF7L2 variant warrants monitoring for early diabetes signs
- **Iron panel (ferritin, TIBC, serum iron)** - HFE H63D heterozygous, mild iron monitoring
- **hs-CRP** - Baseline inflammation marker, interpret carefully given your CRP gene variant

---

*This report is for informational purposes only. It is not medical advice. Consult a healthcare provider before making any health decisions based on genetic data.*"""


# ---------------------------------------------------------------------------
# AUTH ROUTES
# ---------------------------------------------------------------------------

@app.get("/login", response_class=HTMLResponse)
async def login_page(request: Request, error: str = ""):
    if not settings.AUTH_ENABLED:
        return RedirectResponse(url="/", status_code=303)
    return templates.TemplateResponse("login.html", {
        "request": request,
        "error": error,
        "version": __version__,
    })


@app.post("/login")
async def login_submit(
    request: Request,
    email: str = Form(...),
    password: str = Form(...),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(select(User).where(User.email == email))
    user = result.scalar_one_or_none()

    if user is None or not verify_password(password, user.password_hash):
        return templates.TemplateResponse("login.html", {
            "request": request,
            "error": "Invalid email or password.",
            "version": __version__,
        }, status_code=401)

    user.last_login = datetime.now(timezone.utc)
    await db.commit()

    token = await create_session(user.id, db)
    response = RedirectResponse(url="/", status_code=303)
    response.set_cookie(
        key=SESSION_COOKIE,
        value=token,
        httponly=True,
        samesite="strict",
        max_age=86400,
    )
    return response


@app.get("/logout")
async def logout(request: Request, db: AsyncSession = Depends(get_db)):
    token = request.cookies.get(SESSION_COOKIE)
    if token:
        await db.execute(delete(Session).where(Session.id == token))
        await db.commit()

    response = RedirectResponse(url="/login", status_code=303)
    response.delete_cookie(SESSION_COOKIE)
    return response


@app.get("/invite/{token}", response_class=HTMLResponse)
async def invite_page(
    request: Request,
    token: str,
    db: AsyncSession = Depends(get_db),
):
    invite = await validate_invite(token, db)
    if invite is None:
        return templates.TemplateResponse("error.html", {
            "request": request,
            "title": "Invalid Invite",
            "message": "This invite link is invalid, expired, or has already been used.",
            "version": __version__,
        }, status_code=400)

    return templates.TemplateResponse("register.html", {
        "request": request,
        "token": token,
        "invite_email": invite.email or "",
        "version": __version__,
    })


@app.post("/register")
async def register_submit(
    request: Request,
    token: str = Form(...),
    email: str = Form(...),
    display_name: str = Form(...),
    password: str = Form(...),
    db: AsyncSession = Depends(get_db),
):
    invite = await validate_invite(token, db)
    if invite is None:
        raise HTTPException(status_code=400, detail="Invalid or expired invite.")

    # Check if email already taken
    existing = await db.execute(select(User).where(User.email == email))
    if existing.scalar_one_or_none() is not None:
        return templates.TemplateResponse("register.html", {
            "request": request,
            "token": token,
            "invite_email": invite.email or "",
            "error": "An account with this email already exists.",
            "version": __version__,
        }, status_code=400)

    if len(password) < 8:
        return templates.TemplateResponse("register.html", {
            "request": request,
            "token": token,
            "invite_email": invite.email or "",
            "error": "Password must be at least 8 characters.",
            "version": __version__,
        }, status_code=400)

    user = User(
        id=str(uuid.uuid4()),
        email=email,
        display_name=display_name,
        password_hash=hash_password(password),
        is_admin=False,
    )
    db.add(user)

    invite.used_by = user.id
    invite.used_at = datetime.now(timezone.utc)
    await db.commit()

    session_token = await create_session(user.id, db)
    response = RedirectResponse(url="/", status_code=303)
    response.set_cookie(
        key=SESSION_COOKIE,
        value=session_token,
        httponly=True,
        samesite="strict",
        max_age=86400,
    )
    return response


# ---------------------------------------------------------------------------
# MAIN ROUTES
# ---------------------------------------------------------------------------

@app.get("/", response_class=HTMLResponse)
async def dashboard(request: Request, db: AsyncSession = Depends(get_db)):
    user = await get_current_user(request, db)
    if user is None:
        return RedirectResponse(url="/login", status_code=303)

    genomes_result = await db.execute(
        select(Genome).where(Genome.user_id == user.id).order_by(Genome.upload_date.desc())
    )
    genomes = genomes_result.scalars().all()

    # Build genome-centric data: each genome gets its analyses and reports grouped
    genome_data = []
    for genome in genomes:
        analyses_result = await db.execute(
            select(Analysis).where(Analysis.genome_id == genome.id).order_by(Analysis.created_at.desc())
        )
        analyses = analyses_result.scalars().all()

        # Group reports by analysis
        analyses_with_reports = []
        for analysis in analyses:
            reports_result = await db.execute(
                select(Report).where(Report.analysis_id == analysis.id).order_by(Report.report_type)
            )
            reports = reports_result.scalars().all()
            analyses_with_reports.append({
                "analysis": analysis,
                "reports": reports,
            })

        genome_data.append({
            "genome": genome,
            "analyses": analyses_with_reports,
        })

    return templates.TemplateResponse("dashboard.html", {
        "request": request,
        "user": user,
        "genomes": genomes,
        "genome_data": genome_data,
        "version": __version__,
    })


@app.get("/upload", response_class=HTMLResponse)
async def upload_page(request: Request, db: AsyncSession = Depends(get_db)):
    user = await get_current_user(request, db)
    if user is None:
        return RedirectResponse(url="/login", status_code=303)

    return templates.TemplateResponse("upload.html", {
        "request": request,
        "user": user,
        "version": __version__,
    })


@app.post("/upload")
async def upload_submit(
    request: Request,
    file: UploadFile,
    db: AsyncSession = Depends(get_db),
):
    user = await get_current_user(request, db)
    if user is None:
        return RedirectResponse(url="/login", status_code=303)

    if not file.filename:
        raise HTTPException(status_code=400, detail="No file selected.")

    # Detect format from filename
    fname_lower = file.filename.lower()
    if fname_lower.endswith(".vcf") or fname_lower.endswith(".vcf.gz"):
        fmt = "vcf"
    elif fname_lower.endswith(".23andme.txt") or "23andme" in fname_lower:
        fmt = "23andme"
    elif fname_lower.endswith(".txt") or fname_lower.endswith(".csv"):
        fmt = "ancestry"
    else:
        fmt = "unknown"

    # Save file to uploads/{user_id}/
    user_upload_dir = settings.upload_path / user.id
    user_upload_dir.mkdir(parents=True, exist_ok=True)

    file_id = str(uuid.uuid4())
    safe_name = file.filename.replace("/", "_").replace("\\", "_")
    dest_path = user_upload_dir / f"{file_id}_{safe_name}"

    sha256 = hashlib.sha256()
    file_size = 0

    async with aiofiles.open(str(dest_path), "wb") as f:
        while True:
            chunk = await file.read(1024 * 64)
            if not chunk:
                break
            sha256.update(chunk)
            file_size += len(chunk)
            await f.write(chunk)

    if file_size == 0:
        dest_path.unlink(missing_ok=True)
        raise HTTPException(status_code=400, detail="Uploaded file is empty.")

    genome = Genome(
        id=file_id,
        user_id=user.id,
        filename=file.filename,
        file_path=str(dest_path),
        format=fmt,
        snp_count=0,
        parse_status="uploaded",
        file_hash=sha256.hexdigest(),
    )
    db.add(genome)
    await db.commit()

    return RedirectResponse(url=f"/analyze-start/{genome.id}", status_code=303)


@app.get("/analyze-start/{genome_id}", response_class=HTMLResponse)
async def analyze_start_page(
    request: Request,
    genome_id: str,
    db: AsyncSession = Depends(get_db),
):
    user = await get_current_user(request, db)
    if user is None:
        return RedirectResponse(url="/login", status_code=303)

    result = await db.execute(
        select(Genome).where(Genome.id == genome_id, Genome.user_id == user.id)
    )
    genome = result.scalar_one_or_none()
    if genome is None:
        raise HTTPException(status_code=404, detail="Genome not found.")

    return templates.TemplateResponse("analyze_start.html", {
        "request": request,
        "user": user,
        "genome": genome,
        "version": __version__,
    })


@app.post("/analyze/{genome_id}")
async def analyze_submit(
    request: Request,
    genome_id: str,
    db: AsyncSession = Depends(get_db),
):
    user = await get_current_user(request, db)
    if user is None:
        return RedirectResponse(url="/login", status_code=303)

    result = await db.execute(
        select(Genome).where(Genome.id == genome_id, Genome.user_id == user.id)
    )
    genome = result.scalar_one_or_none()
    if genome is None:
        raise HTTPException(status_code=404, detail="Genome not found.")

    analysis = Analysis(
        id=str(uuid.uuid4()),
        genome_id=genome.id,
        user_id=user.id,
        status="pending",
        progress_pct=0.0,
        current_step="Queued for analysis",
    )
    db.add(analysis)
    await db.commit()

    # Fire off the background analysis task
    asyncio.create_task(run_analysis(analysis.id, genome.id, user.id))

    return RedirectResponse(url=f"/analysis/{analysis.id}", status_code=303)


@app.get("/analysis/{analysis_id}", response_class=HTMLResponse)
async def analysis_progress_page(
    request: Request,
    analysis_id: str,
    db: AsyncSession = Depends(get_db),
):
    user = await get_current_user(request, db)
    if user is None:
        return RedirectResponse(url="/login", status_code=303)

    result = await db.execute(
        select(Analysis).where(Analysis.id == analysis_id, Analysis.user_id == user.id)
    )
    analysis = result.scalar_one_or_none()
    if analysis is None:
        raise HTTPException(status_code=404, detail="Analysis not found.")

    return templates.TemplateResponse("analysis_progress.html", {
        "request": request,
        "user": user,
        "analysis": analysis,
        "version": __version__,
    })


@app.get("/api/analysis/{analysis_id}/progress")
async def analysis_progress_sse(
    request: Request,
    analysis_id: str,
    db: AsyncSession = Depends(get_db),
):
    user = await get_current_user(request, db)
    if user is None:
        raise HTTPException(status_code=401, detail="Not authenticated.")

    async def event_stream():
        from genevault.database import async_session_factory

        last_pct = -1.0
        last_step = ""

        while True:
            # Read progress from in-memory store (no DB contention)
            progress = _analysis_progress.get(analysis_id)

            if progress is not None:
                pct = progress["progress_pct"]
                step = progress["current_step"]
                status = progress.get("status", "running")
                error_msg = progress.get("error_message")

                changed = (pct != last_pct or step != last_step)
                if changed:
                    last_pct = pct
                    last_step = step

                    event_data = {
                        "status": status,
                        "progress": pct,
                        "step": step,
                        "matched_snps": progress.get("matched_snps"),
                        "significant_snps": progress.get("significant_snps"),
                    }

                    if status == "complete":
                        # Find the first report for redirect (there are 3 per analysis)
                        async with async_session_factory() as session:
                            rpt = await session.execute(
                                select(Report).where(Report.analysis_id == analysis_id).limit(1)
                            )
                            report = rpt.scalar_one_or_none()
                            if report:
                                event_data["redirect"] = f"/report/{report.id}"
                            else:
                                event_data["redirect"] = "/"

                        # Clean up in-memory state
                        _analysis_progress.pop(analysis_id, None)
                        yield _sse_event(event_data)
                        return

                    if status == "error":
                        event_data["error"] = error_msg or "Unknown error"
                        _analysis_progress.pop(analysis_id, None)
                        yield _sse_event(event_data)
                        return

                    yield _sse_event(event_data)

            await asyncio.sleep(1)

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


def _sse_event(data: dict) -> str:
    return f"data: {json.dumps(data)}\n\n"


@app.get("/report/{report_id}", response_class=HTMLResponse)
async def report_view(
    request: Request,
    report_id: str,
    db: AsyncSession = Depends(get_db),
):
    user = await get_current_user(request, db)
    if user is None:
        return RedirectResponse(url="/login", status_code=303)

    result = await db.execute(
        select(Report).where(Report.id == report_id, Report.user_id == user.id)
    )
    report = result.scalar_one_or_none()
    if report is None:
        raise HTTPException(status_code=404, detail="Report not found.")

    # Fetch all reports for this analysis (for tab navigation)
    all_reports_result = await db.execute(
        select(Report).where(Report.analysis_id == report.analysis_id).order_by(Report.report_type)
    )
    all_reports = all_reports_result.scalars().all()

    # Fetch the associated genome for chat link
    analysis_result = await db.execute(
        select(Analysis).where(Analysis.id == report.analysis_id)
    )
    analysis = analysis_result.scalar_one_or_none()

    return templates.TemplateResponse("report.html", {
        "request": request,
        "user": user,
        "report": report,
        "all_reports": all_reports,
        "analysis": analysis,
        "version": __version__,
    })


@app.get("/report/{report_id}/pdf")
async def report_pdf(
    request: Request,
    report_id: str,
    db: AsyncSession = Depends(get_db),
):
    user = await get_current_user(request, db)
    if user is None:
        return RedirectResponse(url="/login", status_code=303)

    result = await db.execute(
        select(Report).where(Report.id == report_id, Report.user_id == user.id)
    )
    report = result.scalar_one_or_none()
    if report is None:
        raise HTTPException(status_code=404, detail="Report not found.")

    if not report.pdf_path or not Path(report.pdf_path).exists():
        raise HTTPException(status_code=404, detail="PDF not yet generated.")

    return FileResponse(
        report.pdf_path,
        media_type="application/pdf",
        filename=f"genevault-report-{report.report_type}-{report_id[:8]}.pdf",
    )


@app.get("/chat/{genome_id}", response_class=HTMLResponse)
async def chat_page(
    request: Request,
    genome_id: str,
    db: AsyncSession = Depends(get_db),
):
    user = await get_current_user(request, db)
    if user is None:
        return RedirectResponse(url="/login", status_code=303)

    result = await db.execute(
        select(Genome).where(Genome.id == genome_id, Genome.user_id == user.id)
    )
    genome = result.scalar_one_or_none()
    if genome is None:
        raise HTTPException(status_code=404, detail="Genome not found.")

    messages_result = await db.execute(
        select(ChatMessage)
        .where(ChatMessage.genome_id == genome_id, ChatMessage.user_id == user.id)
        .order_by(ChatMessage.created_at.asc())
    )
    messages = messages_result.scalars().all()

    return templates.TemplateResponse("chat.html", {
        "request": request,
        "user": user,
        "genome": genome,
        "messages": messages,
        "version": __version__,
    })


@app.post("/api/chat/{genome_id}")
async def chat_submit(
    request: Request,
    genome_id: str,
    db: AsyncSession = Depends(get_db),
):
    user = await get_current_user(request, db)
    if user is None:
        raise HTTPException(status_code=401, detail="Not authenticated.")

    result = await db.execute(
        select(Genome).where(Genome.id == genome_id, Genome.user_id == user.id)
    )
    genome = result.scalar_one_or_none()
    if genome is None:
        raise HTTPException(status_code=404, detail="Genome not found.")

    body = await request.json()
    user_message = body.get("message", "").strip()
    if not user_message:
        raise HTTPException(status_code=400, detail="Message cannot be empty.")

    # Save user message
    user_msg = ChatMessage(
        id=str(uuid.uuid4()),
        user_id=user.id,
        genome_id=genome_id,
        role="user",
        content=user_message,
    )
    db.add(user_msg)
    await db.commit()

    # Build conversation history for Claude
    history_result = await db.execute(
        select(ChatMessage)
        .where(ChatMessage.genome_id == genome_id, ChatMessage.user_id == user.id)
        .order_by(ChatMessage.created_at.asc())
    )
    history = history_result.scalars().all()

    # Get reports for context
    analyses_result = await db.execute(
        select(Analysis).where(Analysis.genome_id == genome_id, Analysis.user_id == user.id)
    )
    analyses = analyses_result.scalars().all()
    analysis_ids = [a.id for a in analyses]

    report_context = ""
    if analysis_ids:
        reports_result = await db.execute(
            select(Report).where(Report.analysis_id.in_(analysis_ids))
        )
        reports = reports_result.scalars().all()
        for rpt in reports:
            report_context += f"\n--- {rpt.report_type} Report ---\n{rpt.content_md}\n"

    # Call Z.AI GLM-5
    try:
        from openai import AsyncOpenAI

        client = AsyncOpenAI(api_key=settings.ZAI_API_KEY, base_url=settings.ZAI_BASE_URL)

        system_prompt = (
            "You are GeneVault, a genetic health analysis assistant. "
            "You help users understand their genetic data, SNP analysis results, "
            "and health implications. Be accurate, cite specific variants when relevant, "
            "and always remind users that genetic data is for informational purposes only "
            "and should not replace professional medical advice.\n\n"
            f"Genome file: {genome.filename} ({genome.format} format, {genome.snp_count} SNPs)\n"
        )
        if report_context:
            system_prompt += f"\nAnalysis reports for reference:\n{report_context}"

        messages = [{"role": "system", "content": system_prompt}]
        for msg in history:
            messages.append({"role": msg.role, "content": msg.content})

        response = await client.chat.completions.create(
            model="glm-5",
            max_tokens=2048,
            messages=messages,
        )

        assistant_text = response.choices[0].message.content

    except Exception as e:
        logger.error("Z.AI API error: %s", e)
        assistant_text = (
            "I'm sorry, I encountered an error connecting to the AI service. "
            "Please try again in a moment."
        )

    # Save assistant message
    assistant_msg = ChatMessage(
        id=str(uuid.uuid4()),
        user_id=user.id,
        genome_id=genome_id,
        role="assistant",
        content=assistant_text,
    )
    db.add(assistant_msg)
    await db.commit()

    return {"role": "assistant", "content": assistant_text}


# ---------------------------------------------------------------------------
# ADMIN ROUTES
# ---------------------------------------------------------------------------

@app.get("/admin", response_class=HTMLResponse)
async def admin_page(request: Request, db: AsyncSession = Depends(get_db)):
    user = await get_current_user(request, db)
    if user is None or not user.is_admin:
        return RedirectResponse(url="/login", status_code=303)

    users_result = await db.execute(select(User).order_by(User.created_at.desc()))
    users = users_result.scalars().all()

    invites_result = await db.execute(select(Invite).order_by(Invite.created_at.desc()))
    invites = invites_result.scalars().all()

    return templates.TemplateResponse("admin.html", {
        "request": request,
        "user": user,
        "users": users,
        "invites": invites,
        "version": __version__,
    })


@app.post("/admin/invite")
async def admin_create_invite(
    request: Request,
    email: str = Form(default=""),
    db: AsyncSession = Depends(get_db),
):
    user = await get_current_user(request, db)
    if user is None or not user.is_admin:
        return RedirectResponse(url="/login", status_code=303)

    token = await create_invite(user.id, email if email.strip() else None, db)
    invite_url = f"{request.base_url}invite/{token}"

    return RedirectResponse(url=f"/admin?invite_url={invite_url}", status_code=303)


@app.post("/admin/delete-user/{user_id}")
async def admin_delete_user(
    request: Request,
    user_id: str,
    db: AsyncSession = Depends(get_db),
):
    admin = await get_current_user(request, db)
    if admin is None or not admin.is_admin:
        return RedirectResponse(url="/login", status_code=303)

    if user_id == admin.id:
        raise HTTPException(status_code=400, detail="Cannot delete your own account.")

    result = await db.execute(select(User).where(User.id == user_id))
    target_user = result.scalar_one_or_none()
    if target_user is None:
        raise HTTPException(status_code=404, detail="User not found.")

    # Move user upload directory to AI-Pre-Trash
    import shutil
    user_upload_dir = settings.upload_path / user_id
    if user_upload_dir.exists():
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        trash_dir = Path("/home/user/RAID/AI-Pre-Trash/genevault") / timestamp
        trash_dir.mkdir(parents=True, exist_ok=True)
        shutil.move(str(user_upload_dir), str(trash_dir / user_id))

    await db.delete(target_user)
    await db.commit()

    return RedirectResponse(url="/admin", status_code=303)


# ---------------------------------------------------------------------------
# DELETE ANALYSIS / GENOME
# ---------------------------------------------------------------------------

@app.post("/delete-analysis/{analysis_id}")
async def delete_analysis(
    request: Request,
    analysis_id: str,
    db: AsyncSession = Depends(get_db),
):
    user = await get_current_user(request, db)
    if user is None:
        return RedirectResponse(url="/login", status_code=303)

    result = await db.execute(
        select(Analysis).where(Analysis.id == analysis_id, Analysis.user_id == user.id)
    )
    analysis = result.scalar_one_or_none()
    if analysis is None:
        raise HTTPException(status_code=404, detail="Analysis not found.")

    # Delete associated reports first
    reports_result = await db.execute(
        select(Report).where(Report.analysis_id == analysis_id)
    )
    for report in reports_result.scalars().all():
        # Move PDF to trash if it exists
        if report.pdf_path:
            pdf = Path(report.pdf_path)
            if pdf.exists():
                timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
                trash_dir = Path("/home/user/RAID/AI-Pre-Trash/genevault") / timestamp
                trash_dir.mkdir(parents=True, exist_ok=True)
                import shutil
                shutil.move(str(pdf), str(trash_dir / pdf.name))
        await db.delete(report)

    # Delete report directory if it exists
    base_dir = Path(__file__).resolve().parent.parent
    reports_dir = base_dir / "data" / "reports" / analysis_id
    if reports_dir.exists():
        import shutil
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        trash_dir = Path("/home/user/RAID/AI-Pre-Trash/genevault") / timestamp
        trash_dir.mkdir(parents=True, exist_ok=True)
        shutil.move(str(reports_dir), str(trash_dir / analysis_id))

    await db.delete(analysis)
    await db.commit()

    # Clean up in-memory progress if present
    _analysis_progress.pop(analysis_id, None)

    return RedirectResponse(url="/", status_code=303)


@app.post("/delete-genome/{genome_id}")
async def delete_genome(
    request: Request,
    genome_id: str,
    db: AsyncSession = Depends(get_db),
):
    user = await get_current_user(request, db)
    if user is None:
        return RedirectResponse(url="/login", status_code=303)

    result = await db.execute(
        select(Genome).where(Genome.id == genome_id, Genome.user_id == user.id)
    )
    genome = result.scalar_one_or_none()
    if genome is None:
        raise HTTPException(status_code=404, detail="Genome not found.")

    # Delete all analyses and their reports for this genome
    analyses_result = await db.execute(
        select(Analysis).where(Analysis.genome_id == genome_id)
    )
    for analysis in analyses_result.scalars().all():
        reports_result = await db.execute(
            select(Report).where(Report.analysis_id == analysis.id)
        )
        for report in reports_result.scalars().all():
            await db.delete(report)
        _analysis_progress.pop(analysis.id, None)
        await db.delete(analysis)

    # Delete chat messages for this genome
    await db.execute(
        select(ChatMessage).where(ChatMessage.genome_id == genome_id)
    )
    chat_result = await db.execute(
        select(ChatMessage).where(ChatMessage.genome_id == genome_id)
    )
    for msg in chat_result.scalars().all():
        await db.delete(msg)

    # Move genome file to trash
    if genome.file_path:
        genome_file = Path(genome.file_path)
        if genome_file.exists():
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            trash_dir = Path("/home/user/RAID/AI-Pre-Trash/genevault") / timestamp
            trash_dir.mkdir(parents=True, exist_ok=True)
            import shutil
            shutil.move(str(genome_file), str(trash_dir / genome_file.name))

    await db.delete(genome)
    await db.commit()

    return RedirectResponse(url="/", status_code=303)


# ---------------------------------------------------------------------------
# BACKGROUND ANALYSIS TASK
# ---------------------------------------------------------------------------

async def run_analysis(analysis_id: str, genome_id: str, user_id: str) -> None:
    """Background task: runs the full genetic analysis pipeline via AnalysisOrchestrator."""
    from genevault.analysis.orchestrator import AnalysisOrchestrator
    from genevault.database import async_session_factory

    async def _db_update(session: AsyncSession, **kwargs):
        result = await session.execute(select(Analysis).where(Analysis.id == analysis_id))
        analysis = result.scalar_one_or_none()
        if analysis is None:
            return
        for k, v in kwargs.items():
            setattr(analysis, k, v)
        await session.commit()

    async def progress_callback(pct: int, step: str, detail: str):
        # Write to in-memory store only — no DB writes during analysis
        _analysis_progress[analysis_id] = {
            "progress_pct": float(pct),
            "current_step": f"{step} {detail}".strip() if detail else step,
            "status": "running",
        }

    try:
        # Initialize in-memory progress
        _analysis_progress[analysis_id] = {
            "progress_pct": 0.0,
            "current_step": "Starting analysis...",
            "status": "running",
        }

        # Mark as running in DB (single quick write, then release)
        async with async_session_factory() as db:
            await _db_update(
                db,
                status="running",
                started_at=datetime.now(timezone.utc),
                progress_pct=0.0,
                current_step="Starting analysis...",
            )

        # Get genome file path
        async with async_session_factory() as db:
            result = await db.execute(select(Genome).where(Genome.id == genome_id))
            genome = result.scalar_one_or_none()
            if genome is None:
                raise ValueError(f"Genome {genome_id} not found")
            genome_file_path = genome.file_path

        # Run the full orchestrator pipeline
        orchestrator = AnalysisOrchestrator(
            zai_api_key=settings.ZAI_API_KEY,
            zai_base_url=settings.ZAI_BASE_URL,
            clinvar_db_path=str(settings.clinvar_db_path),
        )

        async with async_session_factory() as db:
            reports = await orchestrator.run_full_analysis(
                genome_file_path=genome_file_path,
                analysis_id=analysis_id,
                user_id=user_id,
                db_session=db,
                progress_callback=progress_callback,
            )
            await db.commit()

        # Update genome record with parse info (separate transaction)
        async with async_session_factory() as db:
            result = await db.execute(select(Genome).where(Genome.id == genome_id))
            genome = result.scalar_one_or_none()
            if genome:
                genome.parse_status = "parsed"
                await db.commit()

        # Mark complete in DB
        async with async_session_factory() as db:
            await _db_update(
                db,
                progress_pct=100.0,
                current_step="Analysis complete",
                status="complete",
                completed_at=datetime.now(timezone.utc),
            )

        # Signal completion to SSE via in-memory store
        _analysis_progress[analysis_id] = {
            "progress_pct": 100.0,
            "current_step": "Analysis complete",
            "status": "complete",
        }

    except Exception as e:
        logger.exception("Analysis %s failed: %s", analysis_id, e)
        # Signal error to SSE via in-memory store
        _analysis_progress[analysis_id] = {
            "progress_pct": _analysis_progress.get(analysis_id, {}).get("progress_pct", 0.0),
            "current_step": "Analysis failed",
            "status": "error",
            "error_message": str(e),
        }
        try:
            async with async_session_factory() as db:
                await _db_update(
                    db,
                    status="error",
                    current_step="Analysis failed",
                    error_message=str(e),
                )
        except Exception:
            logger.exception("Failed to update analysis error status")
