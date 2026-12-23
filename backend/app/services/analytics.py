from app.db import get_connection

def overview():
    con = get_connection()
    try:
        names = [r[0] for r in con.execute("SHOW TABLES").fetchall()]
        tables = []
        total = 0
        for name in names:
            rows = int(con.execute(f'SELECT COUNT(*) FROM "{name}"').fetchone()[0])
            cols = [x[0] for x in con.execute(f'DESCRIBE "{name}"').fetchall()]
            tables.append({"name": name, "rows": rows, "columns": cols})
            total += rows
        return {"tables": tables, "total_rows": total}
    finally:
        con.close()


def delivery_performance():
    con = get_connection()
    try:
        table = "olist_orders_dataset"
        names = {r[0] for r in con.execute("SHOW TABLES").fetchall()}

        if table not in names:
            return {
                "available": False,
                "message": "Load Olist data first."
            }

        query = """
        WITH eligible_orders AS (
            SELECT
                order_id,
                DATE_DIFF(
                    'day',
                    CAST(order_estimated_delivery_date AS DATE),
                    CAST(order_delivered_customer_date AS DATE)
                ) AS delay_days,
                DATE_DIFF(
                    'day',
                    CAST(order_purchase_timestamp AS TIMESTAMP),
                    CAST(order_delivered_customer_date AS TIMESTAMP)
                ) AS delivery_days
            FROM olist_orders_dataset
            WHERE order_status = 'delivered'
              AND order_delivered_customer_date IS NOT NULL
              AND order_estimated_delivery_date IS NOT NULL
              AND order_purchase_timestamp IS NOT NULL
        ),
        categorized AS (
            SELECT *,
                CASE
                    WHEN delay_days <= 0 THEN 'On time or early'
                    WHEN delay_days <= 3 THEN '1–3 days late'
                    WHEN delay_days <= 7 THEN '4–7 days late'
                    ELSE 'More than 7 days late'
                END AS delivery_group
            FROM eligible_orders
        )
        SELECT
            delivery_group,
            COUNT(*) AS order_count,
            ROUND(AVG(delivery_days), 2) AS average_delivery_days,
            ROUND(AVG(delay_days), 2) AS average_delay_days,
            ROUND(
                100.0 * COUNT(*) FILTER (WHERE delay_days > 0)
                / COUNT(*), 2
            ) AS late_order_percentage
        FROM categorized
        GROUP BY delivery_group
        ORDER BY
            CASE delivery_group
                WHEN 'On time or early' THEN 1
                WHEN '1–3 days late' THEN 2
                WHEN '4–7 days late' THEN 3
                ELSE 4
            END
        """

        rows = con.execute(query).fetchdf().to_dict(orient="records")

        return {
            "available": True,
            "rows": rows,
            "definition": {
                "population": "Delivered orders with purchase, actual delivery and estimated delivery timestamps.",
                "delay": "Actual delivery date minus estimated delivery date.",
                "on_time": "Delivered on or before estimated date.",
                "average_delivery_days": "Purchase date to actual delivery date.",
                "limitation": "Eight delivered orders in the verified dataset lacked one or both delivery dates and are excluded."
            }
        }

    finally:
        con.close()



def review_drivers():
    con = get_connection()
    try:
        names = {
            r[0] for r in con.execute("SHOW TABLES").fetchall()
        }

        required = {
            "olist_orders_dataset",
            "olist_order_reviews_dataset"
        }

        if not required.issubset(names):
            return {
                "available": False,
                "message": "Load Olist orders and reviews first."
            }

        distribution_query = """
        SELECT
            r.review_score,
            COUNT(*) AS review_records,
            COUNT(DISTINCT r.order_id) AS reviewed_orders,
            ROUND(
                100.0 * COUNT(*) / SUM(COUNT(*)) OVER (),
                2
            ) AS review_percentage
        FROM olist_order_reviews_dataset r
        INNER JOIN olist_orders_dataset o
            ON r.order_id = o.order_id
        WHERE o.order_status = 'delivered'
        GROUP BY r.review_score
        ORDER BY r.review_score
        """

        summary_query = """
        SELECT
            COUNT(*) AS total_review_records,
            COUNT(DISTINCT r.order_id) AS reviewed_orders,
            ROUND(AVG(r.review_score), 3) AS average_review_score,
            COUNT(*) FILTER (
                WHERE r.review_score <= 2
            ) AS low_rating_reviews,
            ROUND(
                100.0 * COUNT(*) FILTER (
                    WHERE r.review_score <= 2
                ) / COUNT(*),
                2
            ) AS low_rating_percentage
        FROM olist_order_reviews_dataset r
        INNER JOIN olist_orders_dataset o
            ON r.order_id = o.order_id
        WHERE o.order_status = 'delivered'
        """

        delivery_query = """
        WITH delivered AS (
            SELECT
                order_id,
                DATE_DIFF(
                    'day',
                    CAST(order_estimated_delivery_date AS DATE),
                    CAST(order_delivered_customer_date AS DATE)
                ) AS delay_days
            FROM olist_orders_dataset
            WHERE order_status = 'delivered'
              AND order_delivered_customer_date IS NOT NULL
              AND order_estimated_delivery_date IS NOT NULL
        )
        SELECT
            CASE
                WHEN d.delay_days <= 0 THEN 'On time or early'
                WHEN d.delay_days <= 3 THEN '1–3 days late'
                WHEN d.delay_days <= 7 THEN '4–7 days late'
                ELSE 'More than 7 days late'
            END AS delivery_group,
            COUNT(*) AS review_records,
            COUNT(DISTINCT r.order_id) AS reviewed_orders,
            ROUND(AVG(r.review_score), 3) AS average_review_score,
            COUNT(*) FILTER (
                WHERE r.review_score <= 2
            ) AS low_rating_reviews,
            ROUND(
                100.0 * COUNT(*) FILTER (
                    WHERE r.review_score <= 2
                ) / COUNT(*),
                2
            ) AS low_rating_percentage
        FROM delivered d
        INNER JOIN olist_order_reviews_dataset r
            ON d.order_id = r.order_id
        GROUP BY 1
        ORDER BY
            CASE delivery_group
                WHEN 'On time or early' THEN 1
                WHEN '1–3 days late' THEN 2
                WHEN '4–7 days late' THEN 3
                ELSE 4
            END
        """

        return {
            "available": True,
            "summary": con.execute(
                summary_query
            ).fetchdf().to_dict(orient="records")[0],
            "distribution": con.execute(
                distribution_query
            ).fetchdf().to_dict(orient="records"),
            "delivery_comparison": con.execute(
                delivery_query
            ).fetchdf().to_dict(orient="records"),
            "definitions": {
                "low_rating": "Review score <= 2",
                "review_record": "A row in the review dataset; review_id alone is not unique.",
                "reviewed_order": "Distinct order_id.",
                "limitation": "Descriptive association only, not proof of causation. Reviews with missing delivery dates are excluded from delivery comparison."
            }
        }

    finally:
        con.close()


def seller_performance():
    con = get_connection()
    try:
        names = {
            r[0] for r in con.execute("SHOW TABLES").fetchall()
        }

        required = {
            "olist_orders_dataset",
            "olist_order_reviews_dataset",
            "olist_order_items_dataset",
            "olist_sellers_dataset"
        }

        if not required.issubset(names):
            return {
                "available": False,
                "message": "Load Olist orders, reviews, items and sellers first."
            }

        query = """
        WITH delivered_reviews AS (
            SELECT
                r.order_id,
                r.review_score
            FROM olist_order_reviews_dataset r
            INNER JOIN olist_orders_dataset o
                ON r.order_id = o.order_id
            WHERE o.order_status = 'delivered'
        ),
        seller_orders AS (
            SELECT DISTINCT
                order_id,
                seller_id
            FROM olist_order_items_dataset
        ),
        seller_reviews AS (
            SELECT
                so.seller_id,
                dr.order_id,
                dr.review_score
            FROM seller_orders so
            INNER JOIN delivered_reviews dr
                ON so.order_id = dr.order_id
        )
        SELECT
            s.seller_id,
            s.seller_city,
            s.seller_state,
            COUNT(*) AS review_seller_associations,
            COUNT(DISTINCT sr.order_id) AS reviewed_orders,
            ROUND(AVG(sr.review_score), 3) AS average_review_score,
            COUNT(*) FILTER (
                WHERE sr.review_score <= 2
            ) AS low_rating_associations,
            ROUND(
                100.0 * COUNT(*) FILTER (
                    WHERE sr.review_score <= 2
                ) / COUNT(*),
                2
            ) AS low_rating_percentage
        FROM seller_reviews sr
        INNER JOIN olist_sellers_dataset s
            ON sr.seller_id = s.seller_id
        GROUP BY
            s.seller_id,
            s.seller_city,
            s.seller_state
        HAVING COUNT(DISTINCT sr.order_id) >= 100
        ORDER BY
            low_rating_percentage DESC,
            reviewed_orders DESC
        """

        rows = con.execute(query).fetchdf().to_dict(
            orient="records"
        )

        return {
            "available": True,
            "minimum_reviewed_orders": 100,
            "seller_count": len(rows),
            "top_low_rating_sellers": rows[:20],
            "definitions": {
                "low_rating": "Review score <= 2",
                "review_seller_association": "A review associated with a distinct seller in its order.",
                "reviewed_orders": "Distinct orders associated with each seller.",
                "limitation": "Multi-seller orders can associate one review with multiple sellers. Results are observational and do not establish seller fault."
            }
        }

    finally:
        con.close()


def category_performance():
    con = get_connection()
    try:
        names = {
            r[0] for r in con.execute("SHOW TABLES").fetchall()
        }

        required = {
            "olist_orders_dataset",
            "olist_order_reviews_dataset",
            "olist_order_items_dataset",
            "olist_products_dataset",
            "product_category_name_translation"
        }

        if not required.issubset(names):
            return {
                "available": False,
                "message": "Load Olist orders, reviews, items, products and category translations first."
            }

        query = """
        WITH delivered_reviews AS (
            SELECT
                r.order_id,
                r.review_score
            FROM olist_order_reviews_dataset r
            INNER JOIN olist_orders_dataset o
                ON r.order_id = o.order_id
            WHERE o.order_status = 'delivered'
        ),
        order_categories AS (
            SELECT DISTINCT
                oi.order_id,
                COALESCE(
                    t.product_category_name_english,
                    p.product_category_name,
                    'unknown'
                ) AS category
            FROM olist_order_items_dataset oi
            INNER JOIN olist_products_dataset p
                ON oi.product_id = p.product_id
            LEFT JOIN product_category_name_translation t
                ON p.product_category_name =
                   t.product_category_name
        ),
        category_reviews AS (
            SELECT
                oc.category,
                dr.order_id,
                dr.review_score
            FROM order_categories oc
            INNER JOIN delivered_reviews dr
                ON oc.order_id = dr.order_id
        )
        SELECT
            category,
            COUNT(*) AS review_category_associations,
            COUNT(DISTINCT order_id) AS reviewed_orders,
            ROUND(AVG(review_score), 3) AS average_review_score,
            COUNT(*) FILTER (
                WHERE review_score <= 2
            ) AS low_rating_associations,
            ROUND(
                100.0 * COUNT(*) FILTER (
                    WHERE review_score <= 2
                ) / COUNT(*),
                2
            ) AS low_rating_percentage
        FROM category_reviews
        GROUP BY category
        HAVING COUNT(DISTINCT order_id) >= 100
        ORDER BY
            low_rating_percentage DESC,
            reviewed_orders DESC
        """

        rows = con.execute(query).fetchdf().to_dict(
            orient="records"
        )

        return {
            "available": True,
            "minimum_reviewed_orders": 100,
            "category_count": len(rows),
            "highest_low_rating_categories": rows[:20],
            "definitions": {
                "low_rating": "Review score <= 2",
                "review_category_association": "A delivered-order review associated with a distinct product category in that order.",
                "reviewed_orders": "Distinct orders associated with each category.",
                "limitation": "An order containing multiple categories contributes its review to each category. Category totals are not mutually exclusive. Results are observational."
            }
        }

    finally:
        con.close()
