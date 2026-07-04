def replace_with_natural_join(new_table_name, old_table_list):
    """Replace a list of tables by a single table containing their natural join."""
    first_table = old_table_list[0]
    query = f"CREATE TABLE \"{new_table_name}\" AS\n"
    query += f"SELECT * \n"
    query += f"FROM \"{first_table}\""
    for table in old_table_list[1:]:
        query += f" NATURAL JOIN \"{table}\""
    query += ";"
    return query