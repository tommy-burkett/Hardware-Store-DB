import os
import sqlite3
import pandas as pd
import numpy as np
from glob import glob

sqlite3.register_adapter(np.int64, lambda x: int(x))
sqlite3.register_adapter(np.int32, lambda x: int(x))

PATH_DB = 'data/store.sqlite'
PATH_TO_LOAD = 'data/to_load/'
PATH_LOADED = 'data/loaded/'
SALES_FILES = 'Sales_*.csv'
STATE_FILE = 'states.csv'
ZIP_FILE = 'zips.csv'
PRODUCT_FILE = 'products.csv'

class BaseDB:

    def __init__(self, 
                 path_db: str,
                 create: bool = False
                ):


        # Internal flag to indicate if we are connected to the database
        self._connected = False

        self.path = os.path.normpath(path_db)

        # Check if the database exists, then either create it
        # or throw an error if create=False
        self._check_exists(create)

        return


    
    def run_query(self,
                  sql: str,
                  params: dict = None,
                  keep_open: bool = False
                 ) -> pd.DataFrame:

        # Make sure we have an active connection
        self._connect()

        
        try:
            # Run the query
            results = pd.read_sql(sql, self._conn, params=params)
        except Exception as e:
            raise type(e)(f'sql: {sql}\nparams: {params}') from e
        finally:
            if not keep_open:
                self._close()
        
        return results 

    
    
    def run_action(self,
                  sql: str,
                  params: dict = None,
                  keep_open: bool = False
                  ) -> int:
        
        # Make sure we have an active connection
        self._connect()
    
        try:
            if params is not None:
                self._curs.execute(sql, params)
            else:
                self._curs.execute(sql)
        except Exception as e:
            self._conn.rollback()
            self._close()
            raise type(e)(f'sql: {sql}\nparams: {params}') from e
        finally:
            if not keep_open:
                self._close()
        
        return self._curs.lastrowid


    
    def _check_exists(self, create: bool) -> None:
        '''
        Check if the database file (and all directories in the path)
        exist. If not create them if create=True, or raise an error
        if create=False.

        If database did not exist, set self._existed=False, otherwise
        set self._existed=True
        '''

        self._existed = True

        # Split the path into individual directories, etc. 
        path_parts = self.path.split(os.sep)

        # Starting in the current directory,
        # check if each subdirectory, and finally the database file, exist
        n = len(path_parts)
        for i in range(n):
            part = os.sep.join(path_parts[:i+1])
            if not os.path.exists(part):
                self._existed = False
                if not create:
                    raise FileNotFoundError(f'{part} does not exist.')
                if i == n-1:
                    print('Creating db')
                    self._connect()
                    self._close()
                else:
                    os.mkdir(part)
                    
        return


    
    def _connect(self) -> None:
        if not self._connected:
            self._conn = sqlite3.connect(self.path)
            self._curs = self._conn.cursor()
            self._curs.execute("PRAGMA foreign_keys=ON;")
            self._connected = True
        return 


    
    def _close(self) -> None:
        self._conn.close()
        self._connected = False
        return 



class StoreDB(BaseDB):
    def __init__(self, 
                 create: bool = True
                ): 
        # Call the constructor for the parent class
        super().__init__(PATH_DB, create)

        # If the database did not exist, we need to create
        # it

        if not self._existed:
            self._create_tables()
        
        return


    
    def _create_tables(self) -> None:
        
        sql = """
            CREATE TABLE tState (
                state_id TEXT PRIMARY KEY,
                state_name TEXT NOT NULL
            )
            ;"""
        self.run_action(sql)

        
        sql = """
            CREATE TABLE tZip (
                zip TEXT NOT NULL PRIMARY KEY CHECK(length(zip)==5),
                city TEXT NOT NULL,
                state_id TEXT NOT NULL REFERENCES tState(state_id)
            )
            ;"""
        self.run_action(sql)

        
        sql = """
            CREATE TABLE tCust (
                cust_id INTEGER PRIMARY KEY AUTOINCREMENT,
                first TEXT NOT NULL,
                last TEXT NOT NULL,
                address TEXT NOT NULL,
                zip TEXT NOT NULL REFERENCES tZip(zip)
            )
            ;"""
        self.run_action(sql)
                
        
        sql = """
            CREATE TABLE tInvoice (
                invoice_id INTEGER PRIMARY KEY AUTOINCREMENT,
                cust_id INTEGER NOT NULL REFERENCES tCust(cust_id),
                year INTEGER NOT NULL CHECK(length(year)==4),
                month INTEGER NOT NULL,
                day INTEGER NOT NULL,
                time TEXT NOT NULL
            )
            ;"""
        self.run_action(sql)


        sql = """
            CREATE TABLE tProd (
                prod_id INTEGER NOT NULL PRIMARY KEY,
                prod_desc TEXT NOT NULL,
                unit_price INTEGER NOT NULL
            )
            ;"""
        self.run_action(sql)

        
        sql = """
            CREATE TABLE tInvoiceDetail (
                invoice_id INTEGER NOT NULL REFERENCES tInvoice(invoice_id),
                prod_id INTEGER NOT NULL REFERENCES tProd(prod_id),
                qty INTEGER NOT NULL
            )
            ;"""
        self.run_action(sql)


        return

    

    def load_state(self,
                  state_id: str,
                  state_name: str,
                  ) -> None:

        sql_select = """
            SELECT state_id
            FROM tState
            WHERE state_id = :state_id
        ;"""
        
        sql_insert = """
            INSERT INTO tState (state_id, state_name)
            VALUES (:state_id, :state_name)
        ;"""
        params = {'state_id': state_id,
              'state_name': state_name
             }
        query = self.run_query(sql_select, params, keep_open=True)
    
        # Create the state_id if it did not exist
        if len(query) == 0:
            state = self.run_action(sql_insert, params, keep_open=True)
        else:
            state = query.values[0][0]
        
        return state


    def load_zip(self,
                  zip: str,
                  city: str,
                  state_id: str
                  ) -> None:

        sql_select = """
            SELECT zip
            FROM tZip
            WHERE zip = :zip
        ;"""
        
        sql_insert = """
            INSERT INTO tZip (zip, city, state_id)
            VALUES (:zip, :city, :state_id)
        ;"""
        params = {'zip': zip,
                  'city': city,
                  'state_id': state_id
             }
        query = self.run_query(sql_select, params, keep_open=True)
    
        # Create the zip_id if it did not exist
        if len(query) == 0:
            zip = self.run_action(sql_insert, params, keep_open=True)
        else:
            zip = query.values[0][0]
        
        return zip

    
    
    def get_customer_id(self,
                       first: str,
                       last: str,
                       address: str,
                       zip: str
                      ) -> int:
        '''
        Get (and create if needed) a cust_id.
        '''
    
        sql_select = """
            SELECT cust_id
            FROM tCust
            WHERE first = :first
                AND last = :last
                AND address = :address
                AND zip = :zip
        ;"""
    
        sql_insert = """
            INSERT INTO tCust (first, last, address, zip)
            VALUES (:first, :last, :address, :zip)
        ;"""
        
    
        params = {'first': first,
                  'last': last,
                  'address': address,
                  'zip': zip,
                 }
    
        # WILL return a cust_id if it exists,
        # otherwise, the dataframe will be empty
        query = self.run_query(sql_select, params, keep_open=True)
    
        # Create the cust_id if it did not exist
        if len(query) == 0:
            cust_id = self.run_action(sql_insert, params, keep_open=True)
        else:
            cust_id = query.values[0][0]
        
        return cust_id


    
    def get_invoice_id(self,
                       cust_id: int,
                       year: int,
                       month: int,
                       day: int,
                       time: str
                      ) -> int:
        '''
        Get (and create if needed) an invoice_id.
        '''
    
        sql_select = """
            SELECT invoice_id
            FROM tInvoice
            WHERE cust_id = :cust_id
                AND year = :year
                AND month = :month
                AND day = :day
                AND time = :time
        ;"""
    
        sql_insert = """
            INSERT INTO tInvoice (cust_id, year, month, day, time)
            VALUES (:cust_id, :year, :month, :day, :time)
        ;"""
        
    
        params = {'cust_id': cust_id,
                  'year': year,
                  'month': month,
                  'day': day,
                  'time': time,
                 }
    
        # WILL return an invoice_id if it exists,
        # otherwise, the dataframe will be empty
        query = self.run_query(sql_select, params, keep_open=True)
    
        # Create the invoice_id if it did not exist
        if len(query) == 0:
            invoice_id = self.run_action(sql_insert, params, keep_open=True)
        else:
            invoice_id = query.values[0][0]
        
        return invoice_id


    
    def load_prod(self,
                  prod_id: int,
                  prod_desc: str,
                  unit_price: int
                 ) -> None:

        sql_select = """
            SELECT prod_id
            FROM tProd
            WHERE prod_id = :prod_id
                AND prod_desc = :prod_desc
        ;"""
        
        sql_insert = """
            INSERT INTO tProd (prod_id, prod_desc, unit_price)
            VALUES (:prod_id, :prod_desc, :unit_price)
        ;"""
        params = {'prod_id': prod_id,
              'prod_desc': prod_desc,
              'unit_price': unit_price
              }
        query = self.run_query(sql_select, params, keep_open=True)
    
        # Create the prod_id if it did not exist
        if len(query) == 0:
            prod = self.run_action(sql_insert, params, keep_open=True)
        else:
            prod = query.values[0][0]
        
        return prod


    
    def load_invoice_detail(self,
                            invoice_id: int,
                            prod_id: int,
                            qty: int
                            ) -> None:

        sql_select = """
            SELECT invoice_id
            FROM tInvoiceDetail
            WHERE invoice_id = :invoice_id
                AND prod_id = :prod_id
        ;"""
        sql_insert = """
                INSERT INTO tInvoiceDetail (invoice_id, prod_id, qty)
            VALUES (:invoice_id, :prod_id, :qty)
        ;"""
        params = {'invoice_id': invoice_id,
              'prod_id': prod_id,
              'qty': qty
             }

        query = self.run_query(sql_select, params, keep_open=True)
    
        # Create the invoice_id if it did not exist
        if len(query) == 0:
            invoice_detail = self.run_action(sql_insert, params, keep_open=True)
        else:
            invoice_detail = query.values[0][0]
        
        return invoice_detail


#################################################################################################
#################################################################################################
############################## LOAD DATA FROM STATE CSV FILE ####################################
#################################################################################################
#################################################################################################
    
    
    def load_state_data(self) -> None:
        '''
        Check if there are any state files that need to be loaded 
        into the database, and pass them to load_state_file
        '''

        files = glob(PATH_TO_LOAD + STATE_FILE)

        for file in files:
            print(f'Loading {file}')
            try:
                self.load_state_file(file)
                # If the file loaded successfully, move it into the loaded directory
                os.rename(file, file.replace(PATH_TO_LOAD, PATH_LOADED))
            except Exception as e:
                type(e)(f'Problem loading file: {file}')


        return 

    def load_state_file(self,
                      file_path: str
                     ) -> None:
        '''
        Clean and load a states.csv into the database
        '''
        
        state = pd.read_csv(file_path)
        
        columns = [
                    'state_id',
                    'state_name'
                  ]

        state.columns = columns

        
        for i, row in enumerate(state.to_dict(orient='records')):

            # Enter the state info onto tState
            self.load_state(row['state_id'],
                           row['state_name']
                           )

        self._conn.commit()
        self._close()
        return


#################################################################################################
#################################################################################################
############################### LOAD DATA FROM ZIP CSV FILE #####################################
#################################################################################################
#################################################################################################


    def load_zip_data(self) -> None:
        '''
        Check if there are any zip files that need to be loaded 
        into the database, and pass them to load_zip_file
        '''

        files = glob(PATH_TO_LOAD + ZIP_FILE)

        for file in files:
            print(f'Loading {file}')
            try:
                self.load_zip_file(file)
                # If the file loaded successfully, move it into the loaded directory
                os.rename(file, file.replace(PATH_TO_LOAD, PATH_LOADED))
            except Exception as e:
                type(e)(f'Problem loading file: {file}')


        return 

    def load_zip_file(self,
                      file_path: str
                     ) -> None:
        '''
        Clean and load a zips.csv into the database
        '''
        
        zip = pd.read_csv(file_path, dtype={'zip': str})

        
        for i, row in enumerate(zip.to_dict(orient='records')):

            # Enter the zip info onto tZip
            self.load_zip(row['zip'],
                          row['city'],
                          row['state_id']
                          )
            

        self._conn.commit()
        self._close()
        return


#################################################################################################
#################################################################################################
########################### LOAD DATA FROM PRODUCTS CSV FILE ####################################
#################################################################################################
#################################################################################################


    def load_product_data(self) -> None:
        '''
        Check if there are any product files that need to be loaded 
        into the database, and pass them to load_product_file
        '''

        files = glob(PATH_TO_LOAD + PRODUCT_FILE)

        for file in files:
            print(f'Loading {file}')
            try:
                self.load_product_file(file)
                # If the file loaded successfully, move it into the loaded directory
                os.rename(file, file.replace(PATH_TO_LOAD, PATH_LOADED))
            except Exception as e:
                type(e)(f'Problem loading file: {file}')


        return 

    def load_product_file(self,
                      file_path: str
                     ) -> None:
        '''
        Clean and load a products.csv into the database
        '''
        
        product = pd.read_csv(file_path)

        
        for i, row in enumerate(product.to_dict(orient='records')):

            # Enter the zip info onto tZip
            self.load_prod(row['prod_id'],
                          row['prod_desc'],
                          row['unit_price']
                          )
            

        self._conn.commit()
        self._close()
        return


#################################################################################################
#################################################################################################
############################# LOAD DATA FROM SALES CSV FILE #####################################
#################################################################################################
#################################################################################################


    def load_new_sales_data(self) -> None:
        '''
        Check if there are any files that need to be loaded 
        into the database, and pass them to load_sales_file
        '''

        files = glob(PATH_TO_LOAD + SALES_FILES)
        sorted_files = sorted(files)
        
        for file in sorted_files:
            print(f'Loading {file}')
            try:
                self.load_sales_file(file)
                # If the file loaded successfully, move it into the loaded directory
                os.rename(file, file.replace(PATH_TO_LOAD, PATH_LOADED))
            except Exception as e:
                type(e)(f'Problem loading file: {file}')


        return 


    
    def load_sales_file(self,
                      file_path: str
                     ) -> None:
        '''
        Clean and load a Sales_*.csv into the database
        '''
        
        data = pd.read_csv(file_path, dtype={'zip': str})
        
        # split date column into date and time
        data[['date', 'time']] = data['date'].str.split(' ', expand=True)

        # split date column into year, month, day
        data[['year', 'month', 'day']] = data['date'].str.split('-', expand=True)
        data.drop(columns='date', inplace=True)

        # set time column as type string
        data['time'] = data['time'].astype(str) 

        # set year column as type integer
        data['year'] = data['year'].astype(int) 

        # set month column as type integer
        data['month'] = data['month'].astype(int) 

        # set day column as type integer
        data['day'] = data['day'].astype(int) 

        columns = [
                    'first',
                    'last',
                    'address',
                    'city',
                    'state_id',
                    'zip',
                    'prod_id',
                    'prod_desc',
                    'unit_price',
                    'qty',
                    'total',
                    'time',
                    'year',
                    'month',
                    'day'
        ]

        data.columns = columns

        
        for i, row in enumerate(data.to_dict(orient='records')):


            # Get or create the cust_id
            cust_id = self.get_customer_id(row['first'],
                                           row['last'],
                                           row['address'],
                                           row['zip']
                                          )

            # Get or create the invoice_id
            invoice_id = self.get_invoice_id(cust_id,
                                             row['year'],
                                             row['month'],
                                             row['day'],
                                             row['time']
                                            )

    
            # Enter the invoice info onto tInvoiceDetail
            self.load_invoice_detail(invoice_id,
                                     row['prod_id'],
                                     row['qty']
                                     )
                           
        self._conn.commit()
        self._close()
        return
    



