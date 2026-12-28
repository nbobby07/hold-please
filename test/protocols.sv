// Bus-functional tests. This bench uses only the same pins a board would see.
`timescale 1ns/1ps
module protocols;
    reg clk=0, rst_n=0, ena=1;
    reg [7:0] host=0, external_pins=255;
    wire [7:0] status, data, oe;
    // Push-pull inputs come from the peer, I2C lines are wired AND with pull-ups.
    wire [7:0] bus = external_pins & (data | ~oe);
    tt_um_nbobby07_hold_please chip(host,status,bus,data,oe,ena,clk,rst_n);
    always #25 clk = ~clk;
    integer cycle=0;
    always @(posedge clk) cycle <= cycle + 1;
    initial #2000000000 $fatal(1,"simulation timeout");

    // Record changes before each rising edge. Keep the peer's contribution
    // separate so the reference model has to resolve the bus itself.
    integer replay;
    wire [41:0] ports = {rst_n,ena,host,external_pins,status,data,oe};
    reg [41:0] prior_ports;
    initial begin
        replay=$fopen("pins.log","w");
        if(!replay) $fatal(1,"cannot open pins.log");
    end
    always @(posedge clk) begin
        if(cycle==1 || (cycle>1 && ports!==prior_ports))
            $fdisplay(replay,"%0d %h %h",cycle,ports[41:24],ports[23:0]);
        prior_ports <= ports;
    end
    final begin
        $fdisplay(replay,"%0d end",cycle);
        $fclose(replay);
    end

    task automatic tick(input integer n);
        repeat(n) @(negedge clk);
    endtask
    task automatic command(input [2:0] op, input [3:0] payload);
        begin
            host[6:0]={op,payload};
            tick(2);
            host[7]=~host[7];
            tick(3);
            if(status[7] !== host[7]) $fatal(1,"ACK failure");
        end
    endtask
    task automatic word(input [2:0] op, input [15:0] value);
        begin
            command(0,value[15:12]); command(0,value[11:8]);
            command(0,value[7:4]); command(0,value[3:0]); command(op,0);
        end
    endtask
    task automatic load(input string path, input [7:0] mask);
        integer file, rc;
        reg [15:0] instruction;
        begin
            command(2,0);
            word(7,mask);
            file=$fopen(path,"r");
            if(!file) $fatal(1,"cannot open %s",path);
            rc=$fscanf(file,"%h",instruction);
            while(rc == 1) begin
                word(1,instruction);
                rc=$fscanf(file,"%h",instruction);
            end
            $fclose(file);
            if(status[6:5] !== 0) $fatal(1,"load failed");
        end
    endtask
    task automatic check_done;
        if(status[6:5] !== 0 || oe !== 0) $fatal(1,"did not halt cleanly %h %h",status,oe);
    endtask
    task automatic check_rx(input [7:0] expected);
        reg [7:0] actual;
        begin
            check_done();
            command(6,0);
            actual[3:0]=status[3:0];
            command(6,1);
            actual[7:4]=status[3:0];
            if(actual !== expected) $fatal(1,"RX %h expected %h",actual,expected);
        end
    endtask

    task automatic uart_tx(input [7:0] value, input integer period);
        integer i;
        reg [9:0] frame;
        begin
            word(4,value);
            tick(3);
            frame={1'b1,value,1'b0};
            for(i=0;i<10;i=i+1) begin
                if (oe !== 1 || data[0] !== frame[i]) $fatal(1,"TX bit %d",i);
                tick(period-1);
                if (oe !== 1 || data[0] !== frame[i]) $fatal(1,"TX duration %d",i);
                tick(1);
            end
            tick(2);
            check_done();
        end
    endtask
    task automatic uart_rx(input [7:0] value, input integer period);
        integer i;
        begin
            command(4,0);
            tick(5);
            external_pins[1]=0;
            tick(period);
            for(i=0;i<8;i=i+1) begin
                external_pins[1]=value[i];
                tick(period);
            end
            external_pins[1]=1;
            tick(period);
            check_rx(value);
        end
    endtask

    integer last_edge;
    task automatic spi_byte(input integer mode, input [7:0] mosi, miso, input bit first);
        integer i;
        reg idle;
        begin
            idle=mode[1];
            for(i=7;i>=0;i=i-1) begin
                if(!mode[0]) external_pins[3]=miso[i];
                while(bus[1] == idle) begin
                    tick(1);
                    if(bus[0] !== 0 || oe[1:0] !== 3) $fatal(1,"SPI deselected early");
                end
                if((!first || i!=7) && cycle-last_edge!=10) $fatal(1,"SPI idle half");
                last_edge=cycle;
                if(mode[0]) external_pins[3]=miso[i];
                else if((oe[2] !== 1 || bus[2] !== mosi[i])) $fatal(1,"SPI lead %d",i);
                while(bus[1] != idle) begin
                    tick(1);
                    if(bus[0] !== 0 || oe[1:0] !== 3) $fatal(1,"SPI deselected early");
                end
                if(cycle-last_edge!=10 || bus[0] !== 0) $fatal(1,"SPI active half or CS");
                last_edge=cycle;
                if(mode[0] && (oe[2] !== 1 || bus[2] !== mosi[i])) $fatal(1,"SPI trail %d",i);
            end
        end
    endtask

    task automatic spi(input integer mode, input [7:0] mosi, miso);
        begin
            word(4,mosi);
            tick(3);
            if (oe[3:0] !== 3 || bus[0] !== 0 || bus[1] !== mode[1]) $fatal(1,"SPI idle or CS");
            spi_byte(mode,mosi,miso,1);
            tick(21);
            if(bus[0] !== 1) $fatal(1,"SPI select");
            tick(21);
            external_pins=255;
            check_rx(miso);
        end
    endtask

    task automatic burst(input integer size);
        integer i;
        reg [7:0] actual;
        begin
            command(2,1);
            for(i=0;i<size;i=i+1) begin
                command(0,i);
                command(0,i);
                command(7,1);
            end
            command(4,1);
            tick(3);
            for(i=0;i<size;i=i+1) spi_byte(0,i*17,255-i*17,i==0);
            external_pins=255;
            tick(24);
            check_done();
            for(i=0;i<size;i=i+1) begin
                command(7,2);
                actual[3:0]=status[3:0];
                command(7,3);
                actual[7:4]=status[3:0];
                if(actual !== size-i) $fatal(1,"RX length");
                command(6,14);
                actual[3:0]=status[3:0];
                command(6,15);
                actual[7:4]=status[3:0];
                if(actual !== 255-i*17) $fatal(1,"RX byte %d",i);
            end
            command(6,15);
            if(status[3:0] !== 0) $fatal(1,"RX overread");
            check_rx(255-(size-1)*17);
        end
    endtask

    integer log_file, captures;
    task automatic dump_capture;
        integer page, entries;
        begin
            command(6,2);
            entries=status[3:0];
            $fwrite(captures,"%h",status[3:0]);
            command(6,3);
            entries=entries+16*status[1:0];
            if (status[3:2] !== 0 || entries==0) $fatal(1,"capture missing or truncated");
            $fwrite(captures,"%h",status[3:0]);
            repeat(entries) begin
                for(page=4;page<=13;page=page+1) begin
                    command(6,page);
                    $fwrite(captures,"%h",status[3:0]);
                end
            end
            $fdisplay(captures,"");
        end
    endtask
    reg open_drain_active=0;
    // Sample between controller updates. Keep full bus history here,
    // independent of the chip's 32-event recorder.
    integer waves, wave_start;
    string wave_name;
    reg recording=0;
    wire [5:0] levels={external_pins[0],status[4],oe[1:0],bus[1:0]};
    reg [5:0] previous;
    always @(posedge clk) begin
        if(recording && (cycle==wave_start || levels!==previous))
            $fdisplay(waves,"%0d %0d",cycle-wave_start,levels);
        previous <= levels;
    end
    task automatic finish_wave;
        begin
            if(recording) $fdisplay(waves,"end %0d",cycle-wave_start);
            recording=0;
        end
    endtask
    always @(negedge clk)
        if(open_drain_active && (oe & data) !== 0) $fatal(1,"open-drain pin driven high");
    task automatic address_phase(input integer low, high, input [7:0] address, output reg nack);
        integer i;
        begin
            open_drain_active=1;
            if(wave_name!="" && wave_name!="every3") begin
                wave_start=cycle;
                recording=1;
                $fdisplay(waves,"%s %0d",wave_name,20000/(low+high));
            end
            tick(high);
            external_pins[1]=0;
            tick(high);
            for(i=7;i>=0;i=i-1) begin
                external_pins[0]=0;
                tick(7);
                external_pins[1]=address[i];
                tick(low-7);
                external_pins[0]=1;
                tick(high);
            end
            external_pins[0]=0;
            tick(7);
            external_pins[1]=1;
            tick(low-7);
            external_pins[0]=1;
            tick(high);
            if(bus[0] !== 1) $fatal(1,"clock low during ACK");
            nack=bus[1];
            external_pins[0]=0;
        end
    endtask

    task automatic stop_bus(input integer low, high);
        begin
            tick(7);
            external_pins[1]=0;
            tick(low-7);
            external_pins[0]=1;
            tick(high);
            external_pins[1]=1;
            tick(high);
            if(bus[1:0] !== 3) $fatal(1,"bus not released after STOP");
            finish_wave();
            open_drain_active=0;
        end
    endtask

    // Only the defective reader samples on a predicted clock edge.
    integer scl_rise, first_zero;
    task automatic transaction(input integer low, high, delay_ticks, broken, trace,
                               input [7:0] address, input bit expect_nack, output [7:0] result);
        integer i, t, origin, rise, sample_at;
        reg sampled, nack;
        begin
            address_phase(low,high,address,nack);
            if(nack !== expect_nack) $fatal(1,"wrong ACK for %h, NACK=%b",address,nack);
            result=0;
            scl_rise=-1;
            first_zero=-1;
            if(!nack) begin
                origin=cycle;
                tick(low);
                external_pins[0]=1;
                #1;
                rise=-1;
                sample_at=low+high/2;
                sampled=0;
                // Record the SCL release and actual sampling instant.
                while(rise<0 || cycle-origin < rise+high) begin
                    t=cycle-origin;
                    if(!bus[1] && first_zero<0) first_zero=t;
                    if(bus[0] && rise<0) begin
                        rise=t;
                        if(!broken) sample_at=rise+high/2;
                    end
                    if(t==sample_at && (broken || rise>=0)) begin
                        result[7]=bus[1];
                        sampled=1;
                        // A controller debug output on pin 2 identifies its sample.
                        if(trace==2) external_pins[2]=0;
                    end
                    if(trace==1) $fdisplay(log_file,"%0d,%0d,%0d,%0d,%0d,%0d,%0d,%0d",low,delay_ticks,broken,t,bus[0],bus[1],status[4],sampled);
                    if(t>1000) $fatal(1,"SCL stuck");
                    tick(1);
                    external_pins[2]=1;
                end
                if(!sampled) $fatal(1,"missing sample");
                scl_rise=rise;
                for(i=6;i>=0;i=i-1) begin
                    external_pins[0]=0;
                    tick(low);
                    external_pins[0]=1;
                    tick(high/2);
                    if(bus[0] !== 1) $fatal(1,"unexpected stretch");
                    result[i]=bus[1];
                    tick(high-high/2);
                end
                external_pins[0]=0;
                tick(low);
                external_pins[0]=1;
                tick(high);
                if(bus[1] !== 1) $fatal(1,"NACK collision");
                external_pins[0]=0;
            end
            stop_bus(low,high);
        end
    endtask

    task automatic read_sensor(input integer low, high, delay_ticks, broken, trace,
                               input [7:0] address, output [7:0] result);
        begin
            word(3,delay_ticks);
            command(4,trace==2 ? 2 : 0);
            transaction(low,high,delay_ticks,broken,trace,address,address!=8'h91,result);
            check_done();
            if(trace==2) dump_capture();
        end
    endtask

    task automatic arm(input string name);
        integer stream;
        reg [6:0] op;
        begin
            wave_name=name;
            stream=$fopen({name,".bus"},"r");
            if(!stream) $fatal(1,"no command stream for %s",name);
            while($fscanf(stream,"%h",op)==1) begin
                command(op[6:4],op[3:0]);
                if(status[5] !== 0) $fatal(1,"load failed for %s",name);
            end
            $fclose(stream);
            if(status[6] !== 1) $fatal(1,"not running: %s",name);
        end
    endtask

    task automatic keyboard;
        integer frame, bit_no, last_rise, fall, start, inhibit;
        reg [10:0] bits;
        reg [23:0] codes;
        begin
            external_pins[0]=0;
            open_drain_active=1;
            arm("ps2");
            wave_name="";
            for(inhibit=0;inhibit<2400;inhibit=inhibit+1) begin
                tick(1);
                if(oe !== 0 || !status[6]) $fatal(1,"PS/2 ignored host inhibit");
            end
            external_pins[0]=1;
            last_rise=cycle;
            start=cycle;
            #1;
            for(frame=0;frame<3;frame=frame+1) begin
                for(bit_no=0;bit_no<11;bit_no=bit_no+1) begin
                    while(bus[0]) begin
                        tick(1);
                        if(cycle-last_rise>1600) $fatal(1,"PS/2 clock never fell");
                    end
                    fall=cycle;
                    if(bit_no==0 && fall-last_rise<1000) $fatal(1,"PS/2 idle too short");
                    if(bit_no!=0 && fall-last_rise!=800) $fatal(1,"PS/2 high time");
                    bits[bit_no]=bus[1];
                    while(!bus[0]) begin
                        tick(1);
                        if(cycle-fall>800 || bus[1]!==bits[bit_no]) $fatal(1,"PS/2 low phase");
                    end
                    if(cycle-fall!=800) $fatal(1,"PS/2 low time");
                    last_rise=cycle;
                end
                if(bits[0]!==0 || bits[10]!==1 || (^bits[9:1])!==1)
                    $fatal(1,"PS/2 framing or parity error %b",bits);
                codes[23-frame*8-:8]=bits[8:1];
            end
            tick(3);
            check_done();
            open_drain_active=0;
            if(codes!==24'h1cf01c || bus!==8'hff) $fatal(1,"PS/2 reply %h",codes);
            $display("PS/2 A down/up: %h, %0d cycles",codes,cycle-start);
        end
    endtask

    task automatic faults(input integer low, high);
        integer attempt;
        reg [7:0] value;
        reg nack;
        begin
            $display("I2C fault tests at %0d kHz",20000/(low+high));
            arm("delay");
            transaction(low,high,0,0,0,8'h91,0,value);
            check_done();
            if(value !== 42 || scl_rise!=159 || scl_rise-first_zero!=8) $fatal(1,"late reply");
            $display("  delay: SCL rose at cycle %0d, data ready %0d cycles earlier",scl_rise,scl_rise-first_zero);

            arm("corrupt");
            transaction(low,high,0,0,0,8'h91,0,value);
            check_done();
            if(value !== 8'haf) $fatal(1,"XOR mask");
            $display("  corrupt: 0x2a XOR 0x85 read as 0x%h",value);

            arm("nack");
            transaction(low,high,0,0,0,8'h91,1,value);
            check_done();
            if(!status[4]) $fatal(1,"missing NACK marker");
            $display("  nack: no ACK on address 0x48");

            arm("stuck");
            address_phase(low,high,8'h91,nack);
            if(nack !== 0) $fatal(1,"no ACK before stuck clock");
            tick(low);
            external_pins[0]=1;
            repeat(1024) begin
                tick(1);
                if(bus[1:0] !== 2'b10 || oe !== 1) $fatal(1,"stuck clock released early");
            end
            command(5,0);
            check_done();
            if(bus[1:0] !== 3) $fatal(1,"host STOP failed to release SCL");
            tick(high);
            finish_wave();
            open_drain_active=0;
            $display("  stuck: SCL held for 1024 cycles, released by host STOP");

            arm("normal");
            transaction(low,high,0,0,0,8'h91,0,value);
            check_done();
            if(value !== 42 || scl_rise!=low) $fatal(1,"recovery");

            arm("intermittent");
            for(attempt=1;attempt<=201;attempt=attempt+1) begin
                transaction(low,high,0,0,0,8'h91,attempt%100==0,value);
                if(status[6:5] !== 2'b10 || (attempt%100!=0 && value !== 42))
                    $fatal(1,"intermittent read %0d returned %h",attempt,value);
            end
            command(5,0);
            check_done();
            $display("  intermittent: only reads 100 and 200 of 201 NACKed");
            arm("every3");
            for(attempt=1;attempt<=7;attempt=attempt+1) begin
                transaction(low,high,0,0,0,8'h93,1,value);
                transaction(low,high,0,0,0,8'h91,attempt%3==0,value);
                if(attempt%3!=0 && value !== 42) $fatal(1,"wrong periodic reply");
            end
            command(5,0);
            check_done();

            arm("setup");
            transaction(low,high,0,0,0,8'h91,0,value);
            check_done();
            if(first_zero<=low || scl_rise-first_zero!=1 || value !== 42) $fatal(1,"setup time");
            $display("  setup: SDA fell %0d ns before SCL rose",50*(scl_rise-first_zero));
        end
    endtask

    integer file, idx, n, speed, mode, period, low, high, d, threshold, rc;
    reg [7:0] a,b,early,correct;
    reg [39:0] hello="HELLO";
    initial begin
        if(!$value$plusargs("N=%d",n)) n=5;
        tick(4);
        rst_n=1;
        waves=$fopen("waves.txt","w");
        if(!waves) $fatal(1,"cannot open waves.txt");
        faults(100,100);
        faults(28,22);
        wave_name="";
        $fclose(waves);
        $display("FAULT TESTS PASS");
        if($test$plusargs("faults-only")) $finish;
        file=$fopen("vectors.hex","r");
        log_file=$fopen("trace.csv","w");
        captures=$fopen("captures.hex","w");
        if (!file || !log_file || !captures) $fatal(1,"file open");
        $fdisplay(log_file,"low,delay,broken,t,scl,sda,marker,sampled");
        command(2,0);
        // Reject illegal opcode, out of range fetch, full program and stuck WAIT.
        word(1,16'hf000); command(4,0); tick(2);
        if(status[6:5] !== 1) $fatal(1,"illegal opcode");
        command(2,0); word(1,16'hc001); command(4,0); tick(3);
        if(status[6:5] !== 1) $fatal(1,"fetch");
        command(2,0); repeat(65) word(1,0);
        if(status[6:5] !== 1) $fatal(1,"overflow");
        command(2,0); word(1,16'h3000); command(4,0); tick(65536);
        if(status[6:5] !== 1 || oe !== 0) $fatal(1,"watchdog");
        for(speed=0;speed<2;speed=speed+1) begin
            period=speed ? 174 : 2083;
            if(speed) load("uart_tx_115200.hex",0);
            else load("uart_tx_9600.hex",0);
            for(idx=4;idx>=0;idx=idx-1) uart_tx(hello[8*idx+:8],period);
            $display("UART TX HELLO (%0d ticks per bit)",period);
            load(speed ? "uart_rx_115200.hex" : "uart_rx_9600.hex",0);
            repeat(8) begin
                rc=$fscanf(file,"%h %h",a,b);
                if(rc!=2) $fatal(1,"vectors exhausted");
                uart_rx(a,period);
            end
        end
        for(mode=0;mode<4;mode=mode+1) begin
            load($sformatf("spi_%0d.hex",mode),0);
            repeat(n) begin
                rc=$fscanf(file,"%h %h",a,b);
                if(rc!=2) $fatal(1,"vectors exhausted");
                spi(mode,a,b);
            end
            $display("SPI mode %0d: %0d duplex transfers",mode,n);
        end

        load("spi_burst.hex",0);
        for(idx=1;idx<=16;idx=idx+1) burst(idx);
        $display("SPI mode 0: 1 through 16 bytes under one chip select");
        keyboard();
        load("sensor.hex",3);
        read_sensor(100,100,0,0,0,8'h90,correct);
        read_sensor(100,100,0,0,0,8'h93,correct);
        for(speed=0;speed<2;speed=speed+1) begin
            low=speed ? 28 : 100;
            high=speed ? 22 : 100;
            threshold=-1;
            for(d=0;d<=180;d=d+1) begin
                read_sensor(low,high,d,1,1,8'h91,early);
                read_sensor(low,high,d,0,1,8'h91,correct);
                if(correct !== 42 || (early !== 42 && early !== 170)) $fatal(1,"sensor %d %d",early,correct);
                if(early!=42 && threshold<0) threshold=d;
                if(threshold>=0 && early!=170) $fatal(1,"nonmonotonic sweep");
            end
            if(threshold<1) $fatal(1,"did not identify boundary");
            read_sensor(low,high,threshold,1,2,8'h91,early);
            read_sensor(low,high,threshold,0,2,8'h91,correct);
            if(early !== 170 || correct !== 42) $fatal(1,"trace changed behavior");
            $display("I2C %0d kHz: first bad delay %0d ticks. Early 170, corrected 42.",speed ? 400 : 100,threshold);
            repeat(n>=2500 ? 500 : 2) begin
                read_sensor(low,high,threshold,1,0,8'h91,early);
                read_sensor(low,high,threshold,0,0,8'h91,correct);
                if(early !== 170 || correct !== 42) $fatal(1,"replay");
            end
        end
        $fclose(log_file);
        $fclose(captures);
        $fclose(file);
        $display("PROTOCOLS PASS");
        $finish;
    end
endmodule
