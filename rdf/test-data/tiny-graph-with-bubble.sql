-- Create tables and insert data for a small graph with a bubble
--          3 -- 4 -- 7
--        /             \
--  1 -- 2 -- 5 --  6 -- 8 -- 9
--
-- All edges from left to right, all signs are ++


CREATE TABLE nodes (name INT PRIMARY KEY);
CREATE TABLE edges (id INT PRIMARY KEY, source INT, target INT, leftsign INT, rightsign INT);
CREATE TABLE sequences (name INT, value); -- empty
CREATE TABLE colors (name INT); -- empty
CREATE TABLE degrees (name INT, total FLOAT); -- empty
-- 

insert into nodes values (1);
insert into nodes values (2);
insert into nodes values (3);
insert into nodes values (4);
insert into nodes values (5);
insert into nodes values (6);
insert into nodes values (7);
insert into nodes values (8);
insert into nodes values (9);

insert into edges values (1, 1, 2, 1, 1);
insert into edges values (2, 2, 5, 1, 1);
insert into edges values (3, 5, 6, 1, 1);
insert into edges values (4, 6, 8, 1, 1);
insert into edges values (5, 8, 9, 1, 1);
insert into edges values (6, 2, 3, 1, 1);
insert into edges values (7, 3, 4, 1, 1);
insert into edges values (8, 4, 7, 1, 1);
insert into edges values (9, 7, 8, 1, 1);
