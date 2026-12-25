// The suggestions the Reflex sample form offers (webui/src/webui/state.py: SPECIES_OPTIONS, REFERENCE_GENOMES,
// SEX_OPTIONS, TISSUE_OPTIONS). Each field stays free text, as the API stores it; these only fill the input's list.
// The species and its builds come from the server's own list (`GET /api/species`) when it has one; these are the fallback.
export const SPECIES = ["Homo sapiens", "Mus musculus", "Rattus norvegicus", "Canis lupus familiaris", "Felis catus", "Danio rerio", "Other"];
export const BUILDS = ["GRCh38", "T2T-CHM13v2.0", "GRCh37", "GRCm39", "GRCm38", "mRatBN7.2", "Rnor_6.0", "ROS_Cfam_1.0", "CanFam3.1",
                "Felis_catus_9.0", "Felis_catus_8.0", "GRCz11", "GRCz10", "custom"];
export const SEXES = ["N/A", "Male", "Female", "Other"];
export const TISSUES = ["Sample tissue", "Saliva", "Blood", "Buccal swab", "Skin", "Hair follicle", "Muscle", "Liver", "Brain", "Tumor",
                 "Cell line", "Other"];
