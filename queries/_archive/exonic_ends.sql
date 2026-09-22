-- Interesting exonic ends:
-- all unitigs:
-- (1) annotated with an exon, with either no incomming or no outgoing neighbour
-- 		annotated with *any* exon,
-- (2) that is not a tip, and
-- (3) that is labelled by at most one exon.
--
-- Computationally, we express the conjunction of properties (1) and (3) as follow:
-- it is the set of all unitigs u labelled by exactly one exon E,
-- except those for which
-- there exists unitigs and edges u_1 -[sign: s_1 s]-> u and u -> [sign: s s_2] u_2
-- with u_1 != u_2 and both u_1 and u_2 belong to exon E.
--
-- Possible alternative definition (more permissive)
-- replace "annotated with *any* exon" by "annotated with *the same* exon"
--
CREATE TEMPORARY TABLE exonic_ends (node, exon) AS (
	WITH
		unique_exon (node, exon) AS (
			SELECT
				annotations.node,
				ANY_VALUE (annotations.annotation)
			FROM
				annotations
				JOIN degrees_total ON annotations.node = degrees_total.node
			WHERE
				SUBSTRING(annotation, 1, 4) = 'Exon'
				AND degrees_total.total <> 1
			GROUP BY
				annotations.node
			HAVING
				COUNT(annotation) = 1
		),
		exon_inbetween_two_exons (node) AS (
			SELECT DISTINCT
				leftedges.target
			FROM
				edges AS leftedges
				JOIN edges AS rightedges ON leftedges.target = rightedges.source
				AND leftedges.rightsign = rightedges.leftsign
				AND leftedges.source != rightedges.target
				JOIN annotations AS leftannotations ON leftannotations.node = leftedges.source
				JOIN annotations AS centerannotations ON centerannotations.node = leftedges.target
				AND leftannotations.annotation = centerannotations.annotation
				AND SUBSTRING(centerannotations.annotation, 1, 4) = 'Exon'
				JOIN annotations AS rightannotations ON rightannotations.node = rightedges.target
				AND rightannotations.annotation = centerannotations.annotation
		)
	SELECT
		unique_exon.node,
		unique_exon.exon
	FROM
		unique_exon
		LEFT JOIN exon_inbetween_two_exons ON unique_exon.node = exon_inbetween_two_exons.node
	WHERE
		exon_inbetween_two_exons.node IS NULL
);